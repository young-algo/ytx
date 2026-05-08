# ytx

Auto-transcribe YouTube playlist additions to cleaned markdown. Drop a video into a
watched playlist; ~2 minutes later a polished `.md` shows up in your notes folder
with TL;DR, section headings, and proper paragraphs.

## How it works

1. `launchd` runs `ytx run` every N seconds (default 120)
2. YouTube Data API enumerates the playlist
3. State file diffs against already-seen video IDs
4. For each new video:
   - Try captions via `youtube-transcript-api`
   - Fall back to `yt-dlp` audio download → `faster-whisper` if no captions
   - Send raw transcript to Claude for a cleanup pass (TL;DR, `## ` sections, paragraphing)
   - Write `.md` with YAML frontmatter to your output dir
   - macOS notification

The "as soon as I add a video" framing is a polling loop, not a push subscription —
YouTube doesn't push playlist-addition events anywhere reliable. 2-minute polling
feels instant in practice.

## Requirements

- macOS
- Python 3.11+
- [`uv`](https://docs.astral.sh/uv/) (`brew install uv`)
- `ffmpeg` for the Whisper fallback (`brew install ffmpeg`)
- A YouTube Data API v3 key (free) and an Anthropic API key

## Setup

```bash
cd ytx
uv sync
cp .env.example .env
# edit .env with your keys + playlist ID
uv run ytx doctor    # verify both APIs
```

### Get a YouTube API key

1. https://console.cloud.google.com → create or pick a project
2. APIs & Services → Library → enable **YouTube Data API v3**
3. APIs & Services → Credentials → Create credentials → API key
4. Paste into `.env` as `YTX_YOUTUBE_API_KEY`

Daily quota is 10,000 units; a `playlistItems.list` call costs 1 unit, so polling
every 2 minutes uses ~720/day. Plenty of headroom.

### Find your playlist ID

Open the playlist on youtube.com — the ID is the `list=` parameter in the URL,
typically starting with `PL`. Note: the special "Watch Later" playlist (`WL`) is
not exposed via the API; use a normal playlist instead.

## Usage

```bash
uv run ytx run -v             # process new videos once (good for testing)
uv run ytx backfill -v        # process the entire playlist
uv run ytx doctor             # smoke-test API access

uv run ytx install-launchd --interval 120   # install + start the agent
uv run ytx uninstall-launchd                # stop + remove
```

Tail the agent's logs:

```bash
tail -f ~/Library/Logs/ytx/ytx.err.log
```

Check it's running:

```bash
launchctl list | grep com.user.ytx
```

## Output format

```markdown
---
title: "Some Video Title"
channel: "Channel Name"
url: https://www.youtube.com/watch?v=...
video_id: ...
published: 2025-04-30T12:34:56+00:00
transcript_source: captions
raw_chars: 38421
generated_at: 2026-05-01T09:12:00-04:00
---

# Some Video Title

**Channel:** Channel Name
**URL:** https://www.youtube.com/watch?v=...
**Source:** captions

## TL;DR
- ...
- ...

## First section heading
[paragraphs]

## Next section heading
[paragraphs]
```

Filename: `YYYY-MM-DD_channel-slug_title-slug.md`.

## Caveats and tuning

**Caption scraping is fragile.** YouTube increasingly throttles
`youtube-transcript-api` from cloud and even residential IPs. The Whisper fallback
catches everything but costs CPU time. If you start seeing 429s, consider routing
the API through a proxy (the library supports `webshare_proxy_config` and similar)
or just let Whisper do all of it.

**Whisper performance on Apple Silicon.** `faster-whisper` runs on CPU only on Mac
(no MPS/Metal support in CTranslate2). On an M-series chip:

| Model     | Quality      | ~Realtime factor |
|-----------|--------------|------------------|
| tiny.en   | rough        | ~30×             |
| base.en   | usable       | ~15×             |
| small.en  | good         | ~5×              |
| medium.en | great        | ~1.5×            |

If you regularly transcribe long podcasts, swap `faster-whisper` for
[`mlx-whisper`](https://github.com/ml-explore/mlx-examples/tree/main/whisper) —
significantly faster on M-series. The transcribe module's `whisper_transcribe`
function is the only place to change.

**Cleanup cost.** With Sonnet, a typical 30-minute video runs roughly $0.02–0.05
for input + output combined. Long podcasts can hit ~$0.20. Switch
`YTX_CLAUDE_MODEL=claude-haiku-4-5-20251001` if you want it ~5× cheaper at some
quality cost on cleanup judgment.

**Failures don't poison the queue.** A video that fails (network, scrape block,
whisper crash) is *not* marked seen; it'll be retried on the next run. The
exception is logged to `~/Library/Logs/ytx/ytx.err.log`.

## File locations

- `~/Library/LaunchAgents/com.user.ytx.plist` — the launchd agent
- `~/Library/Logs/ytx/` — stdout / stderr per run
- `~/.local/share/ytx/state.json` — seen video IDs
- `~/Documents/YouTube-Transcripts/` — output (override with `YTX_OUTPUT_DIR`)

## Project layout

```
ytx/
├── pyproject.toml
├── .env.example
├── README.md
└── src/ytx/
    ├── cli.py          # typer CLI: run / backfill / doctor / install-launchd
    ├── config.py       # env + .env loading
    ├── state.py        # seen-IDs JSON
    ├── youtube.py      # YouTube Data API
    ├── transcribe.py   # captions + Whisper fallback
    ├── cleanup.py      # Claude API cleanup pass with chunking
    ├── render.py       # markdown + frontmatter
    ├── notify.py       # osascript notifications
    └── run.py          # orchestration
```
