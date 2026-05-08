"""Render the final markdown file with YAML frontmatter."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .youtube import VideoMeta


def _yaml_str(s: str) -> str:
    """Quote a string for YAML, escaping double quotes and backslashes."""
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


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
    fname = f"{date}_{meta.channel_slug}_{meta.title_slug}.md"
    return out_dir / fname
