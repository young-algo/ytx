# src/ytx/render.py
"""Render the final markdown file with YAML frontmatter."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import yaml

from .youtube import VideoMeta


def _yaml_str(s: str) -> str:
    """Quote a string for YAML using yaml.safe_dump for correctness."""
    # Use safe_dump to handle newlines, quotes, booleans, control chars
    # safe_dump with default_style='"' gives double-quoted string
    dumped = yaml.safe_dump(s, default_style='"', allow_unicode=True)
    # safe_dump adds trailing newline and quotes, strip to get just the quoted string
    # It returns '"value"\n' - we want '"value"'
    return dumped.strip()


def atomic_write(path: Path, content: str) -> None:
    """Write content atomically via tmp file + replace."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def render_markdown(
    meta: VideoMeta, cleaned: str, *, source: str, raw_chars: int
) -> str:
    fm = (
        "---\n"
        f"title: {_yaml_str(meta.title)}\n"
        f"channel: {_yaml_str(meta.channel)}\n"
        f"url: {meta.url}\n"
        f"video_id: {meta.video_id}\n"
        f"published: {meta.published_at.isoformat()}\n"
        f"transcript_source: {source}\n"
        f"raw_chars: {raw_chars}\n"
        f"generated_at: {datetime.now().astimezone().isoformat(timespec='seconds')}\n"
        "---\n\n"
        f"# {meta.title}\n\n"
        f"**Channel:** {meta.channel}  \n"
        f"**URL:** {meta.url}  \n"
        f"**Source:** {source}\n\n"
        f"{cleaned.strip()}\n"
    )
    return fm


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
