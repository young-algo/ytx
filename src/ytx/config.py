"""Configuration loaded from environment variables (and .env if present)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _path(env: str, default: str) -> Path:
    return Path(os.environ.get(env, default)).expanduser()


def _required(env: str) -> str:
    val = os.environ.get(env)
    if not val:
        raise RuntimeError(
            f"Missing required env var: {env}. "
            f"Copy .env.example to .env and fill it in."
        )
    return val


@dataclass(frozen=True)
class Settings:
    youtube_api_key: str
    anthropic_api_key: str
    playlist_id: str
    output_dir: Path
    state_dir: Path
    whisper_model: str
    claude_model: str
    enable_notifications: bool


def get_settings() -> Settings:
    return Settings(
        youtube_api_key=_required("YTX_YOUTUBE_API_KEY"),
        anthropic_api_key=_required("YTX_ANTHROPIC_API_KEY"),
        playlist_id=_required("YTX_PLAYLIST_ID"),
        output_dir=_path("YTX_OUTPUT_DIR", "~/Documents/YouTube-Transcripts"),
        state_dir=_path("YTX_STATE_DIR", "~/.local/share/ytx"),
        whisper_model=os.environ.get("YTX_WHISPER_MODEL", "base.en"),
        claude_model=os.environ.get("YTX_CLAUDE_MODEL", "claude-sonnet-4-6"),
        enable_notifications=os.environ.get("YTX_NOTIFICATIONS", "true").lower() == "true",
    )
