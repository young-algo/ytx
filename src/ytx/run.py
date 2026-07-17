"""Main orchestration: poll playlist, process new videos."""
from __future__ import annotations

import logging
from pathlib import Path

from .cleanup import cleanup
from .config import Settings
from .notify import notify
from .render import output_path, render_markdown
from .state import State
from .transcribe import get_transcript
from .youtube import VideoMeta, fetch_playlist_items, fetch_video_metadata

log = logging.getLogger(__name__)


def process_video(settings: Settings, meta: VideoMeta) -> Path:
    """Transcribe, clean, and write one video. Returns output path."""
    log.info("→ %s — %s", meta.video_id, meta.title)
    text, source = get_transcript(
        meta.url, meta.video_id, settings.whisper_model
    )
    log.info("  transcript: %d chars from %s", len(text), source)

    cleaned = cleanup(
        text,
        title=meta.title,
        channel=meta.channel,
        url=meta.url,
        model=settings.claude_model,
        api_key=settings.anthropic_api_key,
    )

    out = output_path(settings.output_dir, meta)
    out.write_text(
        render_markdown(meta, cleaned, source=source, raw_chars=len(text))
    )
    log.info("  wrote %s", out)

    if settings.enable_notifications:
        notify("Transcript ready", meta.title[:80])
    return out


def run_once(settings: Settings, *, force: bool = False) -> int:
    """Poll the playlist once. Returns count of new transcripts written."""
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_dir / "state.json")

    items = fetch_playlist_items(settings.youtube_api_key, settings.playlist_id)
    seen = state.seen
    new_items = items if force else [v for v in items if v.video_id not in seen]

    log.info("Playlist: %d items, %d new", len(items), len(new_items))
    if not new_items:
        return 0

    processed = 0
    for meta in new_items:
        try:
            process_video(settings, meta)
            state.mark_seen(meta.video_id)
            processed += 1
        except Exception as e:
            log.exception("Failed to process %s: %s", meta.video_id, e)
            # Don't mark seen — retry on next run

    return processed


def process_single_url(settings: Settings, video_id: str) -> Path:
    """Fetch metadata for one video (not from a playlist) and process it."""
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    meta = fetch_video_metadata(settings.youtube_api_key, video_id)
    return process_video(settings, meta)
