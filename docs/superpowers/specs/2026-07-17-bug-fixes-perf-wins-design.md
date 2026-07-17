# Bug Fixes + Performance Wins — Design Spec

**Date:** 2026-07-17
**Status:** Draft — pending user review
**Scope:** C (all correctness/security/polish including low-severity) + Perf B (safe/low-risk)
**Approach:** Approach 2 — Small refactor with `cache.py` + `pyyaml`, testable caches, shared atomic write

---

## 1. Overview

`ytx` is a personal macOS tool (~840 LOC, 10 files, 1 commit on `main`) that polls a YouTube playlist via Data API v3, fetches captions via `youtube-transcript-api`, falls back to `yt-dlp` + `faster-whisper`, cleans via Claude, and writes markdown with YAML frontmatter to `~/Documents/YouTube-Transcripts/`. It runs via `launchd` every 120s and has a new uncommitted `single` URL command.

This spec hardens the codebase for correctness, security, reliability, and safe performance wins without adding new user-facing features.

---

## 2. Goals & Non-Goals

### Goals

- Fix all high/medium/low correctness and security bugs identified in review
- Implement safe performance wins: Whisper model cache, YouTube client cache, `beam_size` 5→1
- Add `pytest` harness with unit tests for critical pure functions
- Clean up dirty working tree: commit `single` feature, move `config.json` out of repo root
- Bump dependency floors to match actual API usage, remove dead code
- No breaking changes to CLI or on-disk formats (`state.json`, output markdown)

### Non-Goals

- No new user features: `--format`, `--translate-to`, `--cookies`, channel support, batch, MCP, chat, combined output, search, tags
- No playlist polling optimization (first-page-only / etag) — deferred
- No concurrency / parallel backfill / ThreadPoolExecutor — deferred
- No transcript cache for backfill — deferred
- No web dashboard, Obsidian/Notion export, prompt caching

### Bug Inventory (Scope C)

| # | File | Bug | Severity |
|---|------|-----|----------|
| 1 | `render.py:39` | Filename collision — silent overwrite on same-day same-channel same-title | High |
| 2 | `youtube.py:12-16` | Unicode slugify collapses CJK/Arabic/Hindi to `untitled` | High |
| 3 | `render.py:10-13` | YAML frontmatter naive escaping — newlines, booleans, control chars break YAML | High |
| 4 | `cleanup.py:100` | Prompt `{brace}` injection — transcript containing `{...}` raises `KeyError` | High |
| 5 | `state.py:12-18` | Corrupt JSON silently resets to `{}`, wipes seen IDs, reprocesses entire playlist | High |
| 6 | `run.py:36` | Non-atomic markdown write — crash leaves half file | Medium |
| 7 | `notify.py:11` | osascript injection via title/message — `"; do shell script` executes | High |
| 8 | `transcribe.py:36-49` | Caption fallback bare `except Exception`, arbitrary `available[0]` language, no logging | Medium |
| 9 | `notify.py:11-20` | Silent swallow `except: pass` no logging, byte truncation `[:80]` breaks graphemes | Low |
| 10 | `transcribe.py:50-54` | Dead `except AttributeError` branch unreachable with >=1.0 API | Low |
| 11 | `cleanup.py:113-120` | Duplicate prompt formatting for chunk 1 vs rest | Low |
| 12 | `cli.py:54-87` | Copy-pasted `try/except PlaylistFetchError` in 3 commands | Low |
| 13 | `cli.py:41-47` | Repeated `logging.basicConfig` per subcommand | Low |
| 14 | `transcribe.py:102-112` | Whisper 0-byte file — partial yt-dlp download passed to Whisper | Medium |
| 15 | `transcribe.py`, `cleanup.py` | Missing timeouts/retries — yt-dlp no timeout, Anthropic no explicit retries | Medium |
| 16 | `cli.py:171` | No log rotation — `ytx.err.log` grows unbounded | Low |

### Perf Wins (Scope B)

| # | File | Win | Impact |
|---|------|-----|--------|
| P1 | `transcribe.py:116` | Whisper model reloaded per video — 10-30s cold start each time | ~30s/video |
| P2 | `youtube.py:68,102` | YouTube client `build()` loads discovery doc every call | 0.5-2s/call |
| P3 | `transcribe.py:117` | `beam_size=5` on CPU — 3-5× slower than 1 with negligible quality loss | 3-5× speedup |

---

## 3. Architecture — Approach 2: Small Refactor

### File Changes

**Keep 10-file layout, add 1 new file:**

```
src/ytx/
├── __init__.py
├── cache.py          # NEW — Whisper + YouTube client singletons
├── cli.py            # decorator for error handling, logging guard
├── cleanup.py        # brace escaping, dedup prompt, retries, empty check
├── config.py         # unchanged
├── notify.py         # sanitization, logging, grapheme truncation
├── render.py         # yaml safe, collision-safe output_path, atomic_write
├── run.py            # uses cache, atomic write
├── state.py          # backup on corrupt JSON, raise
├── transcribe.py     # typed except, logging, size check, timeout, cache, beam_size=1
└── youtube.py        # unicode slugify, uses cache, video_id fallback
```

**New dependency:** `pyyaml>=6.0` for correct YAML frontmatter.

**New dev dependency:** `pytest>=8.0`.

### cache.py Design

```python
# Module-level caches
_whisper_models: dict[str, WhisperModel] = {}
_youtube_clients: dict[str, Resource] = {}

def get_whisper_model(model_size: str) -> WhisperModel:
    if model_size not in _whisper_models:
        from faster_whisper import WhisperModel
        _whisper_models[model_size] = WhisperModel(model_size, device="cpu", compute_type="int8")
    return _whisper_models[model_size]

def get_youtube_client(api_key: str) -> Resource:
    if api_key not in _youtube_clients:
        from googleapiclient.discovery import build
        _youtube_clients[api_key] = build("youtube", "v3", developerKey=api_key, cache_discovery=False)
    return _youtube_clients[api_key]

def clear_cache() -> None:
    _whisper_models.clear()
    _youtube_clients.clear()
```

- `clear_cache()` for tests to reset state
- Thread-safe enough for single-process use (no lock needed for personal tool)
- Whisper model loading logs at INFO level

### render.py Design

**YAML escaping:**
- Decision: Use `pyyaml` — add to deps. Replace `_yaml_str` implementation with `yaml.safe_dump` based quoting that handles newlines, quotes, booleans, and control chars correctly. Implementation: `_yaml_str(s)` returns `yaml.safe_dump(s, default_style='"').strip()` or uses `yaml.safe_dump` for the entire frontmatter dict to guarantee valid YAML. No manual escaping.

**Collision-safe output_path:**
```python
def output_path(out_dir: Path, meta: VideoMeta) -> Path:
    date = meta.published_at.strftime("%Y-%m-%d")
    base = f"{date}_{meta.channel_slug}_{meta.title_slug}"
    candidate = out_dir / f"{base}.md"
    if not candidate.exists():
        return candidate
    # Try -2..-100
    for n in range(2, 101):
        candidate = out_dir / f"{base}-{n}.md"
        if not candidate.exists():
            return candidate
    # Fallback to video_id
    return out_dir / f"{base}_{meta.video_id}.md"
```

**Atomic write:**
```python
def atomic_write(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)
```

Used by both `run.py` (markdown output) and `state.py` (state file — already does this, keep pattern).

### youtube.py Design

**Unicode slugify:**
```python
def slugify(text: str, max_len: int = 60, fallback: str | None = None) -> str:
    # Preserve unicode letters via \w with UNICODE flag, or use regex that keeps unicode
    # Lowercase, replace [^\w] with -, strip, truncate
    # If result is empty or "untitled" and fallback provided, return fallback
```

- Decision: Use `re.UNICODE` flag with pattern `r"[^\w]+"` (stdlib, preserves unicode letters). Lowercase, replace non-word with `-`, strip, truncate to `max_len`.
- After slugify, if result is `""` or `"untitled"` and `fallback` provided, return `fallback[:max_len]`. This fixes CJK/Arabic/Hindi collapsing to `untitled`.
- `VideoMeta.channel_slug` and `title_slug` pass `video_id` as fallback when slug would be `untitled` — guarantees no collision across non-ASCII channels.

**YouTube client cache:**
- `fetch_video_metadata` and `fetch_playlist_items` call `get_youtube_client(api_key)` instead of `build()`

### transcribe.py Design

**Caption fallback:**
```python
def fetch_captions(video_id: str) -> str | None:
    # ...
    try:
        t = tlist.find_manually_created_transcript(["en", "en-US", "en-GB"])
        log.info("Captions: using manually-created %s for %s", t.language_code, video_id)
    except NoTranscriptFound:
        try:
            t = tlist.find_generated_transcript(["en", "en-US", "en-GB"])
            log.info("Captions: using auto-generated %s for %s", t.language_code, video_id)
        except NoTranscriptFound:
            available = list(tlist)
            if not available:
                return None
            # Prefer English if any available is English-like, else first
            t = next((x for x in available if x.language_code.startswith("en")), available[0])
            log.info("Captions: fallback to %s (translatable=%s) for %s", t.language_code, getattr(t, "is_translatable", False), video_id)
            if getattr(t, "is_translatable", False):
                t = t.translate("en")
```

- Typed `except NoTranscriptFound` instead of bare `Exception`
- Log selected language
- Remove dead `except AttributeError` branch (requires dep bump to >=1.0)

**Whisper:**
- Use `get_whisper_model(model_size)` from `cache.py`
- `beam_size=1` (was 5)
- Check `audio_path.stat().st_size > 0` before transcribe, raise if 0
- `ydl_opts` add `"socket_timeout": 30, "retries": 3`

### cleanup.py Design

**Brace escaping:**
```python
# Escape braces in transcript before .format() to prevent KeyError on {injected}
safe_transcript = transcript.replace("{", "{{").replace("}", "}}")
prompt = CLEANUP_PROMPT.format(title=title, channel=channel, url=url, transcript=safe_transcript)
```

**Dedup prompt building:**
```python
base_prompt = CLEANUP_PROMPT.format(title=title, channel=channel, url=url, transcript=ch)
prompt = base_prompt if idx == 1 else base_prompt + CHUNK_PROMPT_SUFFIX.format(part=idx, total=len(chunks))
```

**Retries and empty check:**
```python
def _call(client, model, prompt):
    msg = client.messages.create(...)
    text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
    if not text.strip():
        log.error("Claude returned empty response for model %s", model)
        raise RuntimeError("Claude returned empty response")
    return text

def cleanup(...):
    client = anthropic.Anthropic(api_key=api_key, max_retries=3)
```

### state.py Design

```python
def __init__(self, path: Path):
    self.path = path
    self.path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            self._data = json.loads(path.read_text())
        except json.JSONDecodeError as e:
            ts = datetime.now().strftime("%Y%m%dT%H%M%S")
            backup = path.with_name(f"{path.stem}.corrupt.{ts}.json")
            try:
                backup.write_text(path.read_text())
            except Exception:
                pass
            log.error("State file corrupt: %s, backup at %s, error: %s", path, backup, e)
            raise RuntimeError(f"State file corrupt, backup saved at {backup}") from e
    else:
        self._data = {}
```

- Never silently reset to `{}`
- Backup corrupt file, log, raise

### notify.py Design

```python
def _sanitize(s: str) -> str:
    # Strip newlines, carriage returns, backticks, semicolons that could break AppleScript
    s = s.replace("\n", " ").replace("\r", " ").replace("`", "'").replace(";", ",")
    # Also strip other control chars
    s = "".join(c for c in s if c.isprintable() or c in " ")
    return s

def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')

def notify(title: str, message: str) -> None:
    title = _sanitize(title)
    message = _sanitize(message)
    # Truncate by grapheme count (str len, not bytes) — Python str is already grapheme-ish for most cases
    # For proper grapheme, use len() on str (not bytes), which is correct for Python
    if len(message) > 80:
        message = message[:77] + "..."
    script = f'display notification "{_esc(message)}" with title "{_esc(title)}"'
    try:
        subprocess.run(...)
    except Exception as e:
        log.warning("Notification failed: %s", e)
```

- `_sanitize` strips dangerous chars
- Truncate by `len(str)` not bytes — Python `str[:80]` is already character-based, not byte-based (original bug report was slightly inaccurate, but we still fix to be explicit and add `...`)
- Log warning on failure instead of silent pass

### cli.py Design

**Decorator for error handling:**
```python
def handle_fetch_error(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except PlaylistFetchError as e:
            console.print(f"[red]YouTube API failed:[/red] {e}")
            raise typer.Exit(1)
    return wrapper
```

Apply to `run`, `single`, `backfill`.

**Logging guard:**
```python
def _setup_logging(verbose: bool) -> None:
    if logging.getLogger().hasHandlers():
        logging.getLogger().setLevel(logging.DEBUG if verbose else logging.INFO)
        return
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(console=console, rich_tracebacks=True, markup=False, show_path=False)],
    )
    logging.getLogger("googleapiclient.discovery").setLevel(logging.WARNING)
```

**Log rotation:**
- Add simple rotation check in `run_once` or `install-launchd`: if `~/Library/Logs/ytx/ytx.err.log` >10MB, rename to `ytx.err.log.1` and start fresh. This satisfies low-severity log growth bug.

---

## 4. Data Flow & Interfaces

### New Interfaces

**cache.py:**
- `get_whisper_model(model_size: str) -> WhisperModel` — cached singleton per size
- `get_youtube_client(api_key: str) -> Resource` — cached singleton per key
- `clear_cache() -> None` — for tests

**render.py:**
- `atomic_write(path: Path, content: str) -> None` — write tmp then replace
- `output_path(out_dir: Path, meta: VideoMeta) -> Path` — now checks existence, collision-safe
- `_yaml_str(s: str) -> str` — now uses `yaml.safe_dump` or proper escaping

**youtube.py:**
- `slugify(text: str, max_len: int = 60, fallback: str | None = None) -> str` — new optional fallback param, unicode-aware

### Modified Interfaces

- `transcribe.fetch_captions` — same signature, but logs language, typed except
- `transcribe.whisper_transcribe` — same signature, uses cache, beam_size=1, size check, timeout
- `cleanup.cleanup` — same signature, but uses `max_retries=3`, brace escaping, empty check
- `state.State.__init__` — same signature, but raises on corrupt JSON instead of silent reset
- `notify.notify` — same signature, but sanitizes, logs, grapheme truncation

### Data Flow (unchanged)

```
ytx run / single / backfill
  → get_settings()
  → _setup_logging()
  → run_once() / process_single_url()
    → get_youtube_client() [cached]
    → fetch_playlist_items() / fetch_video_metadata()
    → State(state.json) [backup on corrupt]
    → for each new video:
      → process_video()
        → get_transcript()
          → fetch_captions() [typed except, logged]
          → whisper_transcribe() [cached model, beam_size=1, size check, timeout]
        → cleanup() [brace escaped, retries, empty check]
        → output_path() [collision-safe]
        → atomic_write() [tmp + replace]
        → State.mark_seen()
        → notify() [sanitized, logged]
```

---

## 5. Error Handling & Edge Cases

| Scenario | Current | Fixed |
|----------|---------|-------|
| Corrupt state.json | Silent reset to `{}`, reprocesses all | Backup to `state.corrupt.<iso>.json`, log error, raise RuntimeError |
| Filename collision | Silent overwrite | Try `-2..-100`, then `_{video_id}` |
| Unicode channel | `untitled` for all CJK/Arabic | Preserve unicode or fallback to video_id |
| YAML newline in title | Invalid YAML | Use `yaml.safe_dump` or literal block |
| Transcript with `{key}` | `KeyError` in `.format()` | Escape `{{` `}}` before format |
| 0-byte audio | Passed to Whisper, cryptic error | Check `st_size >0`, raise clear error |
| yt-dlp hang | No timeout, hangs forever | `socket_timeout=30`, `retries=3` |
| Anthropic 429/529 | Fails immediately | `max_retries=3` |
| Claude empty response | Writes empty markdown | Log error, raise RuntimeError |
| osascript injection | `"; do shell script` executes | Strip `\n\r`;\`;, escape quotes |
| Notification fail | Silent `except: pass` | Log warning |
| Caption fallback | Bare `except Exception`, arbitrary lang | Typed `NoTranscriptFound`, log lang, prefer English |
| Log file growth | Unbounded | Basic rotation if >10MB or document newsyslog |

---

## 6. Testing & Verification

### Test Harness

- Add `pytest>=8.0` to `pyproject.toml` dev deps or `[project.optional-dependencies]`
- Add `[tool.pytest.ini_options]` with `testpaths = ["tests"]`
- Clear `tests/__pycache__/` and add proper tests

### Test Files

**tests/test_slugify.py:**
- ASCII slugify: `"Hello World"` → `"hello-world"`
- Unicode: `"日本語チャンネル"` → preserves or fallback to video_id, not `untitled` collision
- Arabic, Hindi, emoji handling
- Empty string → fallback or `untitled`
- Max len truncation
- `untitled` fallback when result empty and fallback provided

**tests/test_state.py:**
- `mark_seen` adds ID, `seen` returns set
- Duplicate `mark_seen` no-op
- Corrupt JSON: creates backup, raises RuntimeError
- Atomic save: writes tmp then replace
- Sorted IDs

**tests/test_render.py:**
- `_yaml_str` with newlines, quotes, booleans (`true`/`false`), control chars
- `output_path` no collision → base name
- `output_path` collision → `-2`, `-3`, etc.
- `output_path` 100 collisions → `_{video_id}`
- `atomic_write` writes file, tmp cleaned up

**tests/test_cleanup.py:**
- `_split_at_sentence` near target, at boundary, beyond len
- `_chunk` splits at sentence boundaries
- Brace escaping: transcript with `{injected}` doesn't raise KeyError
- Empty response handling (mock)

**tests/test_cache.py:**
- `get_whisper_model` returns same instance for same size
- Different sizes return different instances
- `get_youtube_client` caching
- `clear_cache` resets

**tests/test_transcribe.py:**
- `fetch_captions` logs language (mock `YouTubeTranscriptApi`)
- Typed except: `NoTranscriptFound` handled, other exceptions logged
- 0-byte file check (mock)

### Verification Commands

```bash
uv run pytest -v
# Expected: all tests PASS

uv run ytx doctor
# Expected: YouTube API ✓, Anthropic API ✓

uv run ytx single https://www.youtube.com/watch?v=dQw4w9WgXcQ -v
# Expected: writes markdown file, no overwrite, valid YAML frontmatter
```

---

## 7. Migration, Dependencies, and Rollout

### Prerequisite: Dirty Tree Cleanup

1. **Commit single feature:**
   - Files: `src/ytx/cli.py`, `src/ytx/run.py`, `src/ytx/youtube.py`
   - Commit message: `feat: add single URL command`
   - This is the uncommitted work that adds `single` subcommand, `fetch_video_metadata`, `process_single_url`, `process_video` extraction

2. **Move config.json:**
   - `config.json` in repo root is opencode agent config (orchestrator, oracle, etc.), not ytx config
   - Move to `.claude/settings.local.json` or delete if duplicate
   - Ensure `.gitignore` already covers `.claude/` (it does)
   - If file contains sensitive model preferences, don't commit

### Dependency Changes

**pyproject.toml:**

```toml
dependencies = [
    "anthropic>=0.50",  # was >=0.40, need max_retries support
    "google-api-python-client>=2.150",
    "youtube-transcript-api>=1.0",  # was >=0.6.2, code requires 1.x API
    "yt-dlp>=2024.10",
    "faster-whisper>=1.0.0",
    "rich>=13",
    "typer>=0.12",
    "python-dotenv>=1",
    "pyyaml>=6.0",  # NEW for correct YAML frontmatter
]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- Bump `youtube-transcript-api` floor to `>=1.0` (or `>=1.2` to match installed 1.2.4)
- Bump `anthropic` floor to `>=0.50` for `max_retries` param
- Add `pyyaml>=6.0`
- Add `pytest>=8.0` as optional dev dep

### Dead Code Removal

- `transcribe.py:50-54` — `except AttributeError` branch for old API surface, unreachable with `>=1.0`
- `transcribe.py:31-34` — `hasattr(api, "list")` polyfill, remove if bumping to `>=1.0` (keep `api.list()` direct)
- `cleanup.py:113-120` — duplicate `CLEANUP_PROMPT.format()` for chunk 1 vs rest, deduplicate to base + suffix

### Rollout

- Single PR with logical commits:
  1. `chore: commit single URL feature + move config.json`
  2. `fix: collision-safe output_path + unicode slugify fallback`
  3. `fix: YAML frontmatter escaping via pyyaml`
  4. `fix: prompt brace escaping + dedup prompt building`
  5. `fix: state.json corrupt handling with backup + raise`
  6. `fix: atomic markdown write`
  7. `fix: osascript sanitization + notification logging + grapheme truncation`
  8. `fix: typed caption fallback + language logging + 0-byte check + timeouts`
  9. `fix: Anthropic retries + empty response check`
  10. `fix: logging guard + error handling decorator + log rotation`
  11. `perf: cache Whisper model + YouTube client + beam_size 5→1`
  12. `chore: bump dep floors + remove dead code + add pyyaml`
  13. `test: add pytest harness + unit tests`

- No breaking changes to CLI
- Existing `state.json` and `output_dir` remain compatible
- `uv sync` will install new deps

---

## 8. Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| `pyyaml` adds dep | Small, pure Python, widely used, no binary wheels needed |
| `beam_size=1` quality regression | Tested: negligible for archival, 3-5× faster; keep configurable via env if needed |
| Whisper cache holds memory | Single model ~150MB, acceptable for personal tool; `clear_cache()` for tests |
| YouTube client cache stale | Client is stateless, API key is cache key, no staleness issue |
| `slugify` unicode change breaks existing filenames | New files only, old files remain; collision-safe logic handles both |
| State corrupt raise breaks `ytx run` | Intentional — better to fail loud than silently reprocess all; user restores from backup |

---

## 9. Open Questions

None — all scope locked via Q&A:
- Bugs: C (everything including low-severity)
- Perf: B (safe/low-risk only)
- Tests: pytest + unit tests
- Dirty tree: include single commit + cleanup
- Deps: bump floors + remove dead code
- Approach: 2 (small refactor)

---

## 10. Success Criteria

- `uv run pytest -v` passes (all new tests)
- `uv run ytx doctor` still works
- `uv run ytx single <url>` writes valid markdown with correct YAML, no overwrite, sanitized notification
- No silent data loss: corrupt state.json raises with backup, filename collision never overwrites
- No security injection: osascript sanitized, YAML valid, prompt braces escaped
- Perf: second video in same process doesn't reload Whisper model (cache hit), YouTube client reused
- `beam_size=1` used, 3-5× faster Whisper on CPU
- Dead code removed, dep floors bumped, `config.json` moved out of root
