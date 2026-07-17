# src/ytx/transcribe.py
"""Get a transcript for a video, preferring captions, falling back to Whisper."""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Literal

from .cache import get_whisper_model

log = logging.getLogger(__name__)

Source = Literal["captions", "whisper"]

try:
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import (
        NoTranscriptFound,
        RequestBlocked,
        TranscriptsDisabled,
        VideoUnavailable,
    )
except ImportError:
    YouTubeTranscriptApi = None  # type: ignore
    NoTranscriptFound = Exception  # type: ignore
    RequestBlocked = Exception  # type: ignore
    TranscriptsDisabled = Exception  # type: ignore
    VideoUnavailable = Exception  # type: ignore


def fetch_captions(video_id: str) -> str | None:
    """Pull captions via youtube-transcript-api. Returns plain text or None."""
    if YouTubeTranscriptApi is None:
        log.warning("youtube-transcript-api not available")
        return None

    try:
        api = YouTubeTranscriptApi()
        tlist = api.list(video_id)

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
                # Prefer English if available
                t = next(
                    (x for x in available if x.language_code.startswith("en")),
                    available[0],
                )
                log.info(
                    "Captions: fallback to %s (translatable=%s) for %s",
                    t.language_code,
                    getattr(t, "is_translatable", False),
                    video_id,
                )
                if getattr(t, "is_translatable", False):
                    t = t.translate("en")

        data = t.fetch()

        out_parts: list[str] = []
        for d in data:
            if isinstance(d, dict):
                txt = d.get("text", "")
            else:
                txt = getattr(d, "text", "")
            txt = (txt or "").replace("\n", " ").strip()
            if txt:
                out_parts.append(txt)
        joined = " ".join(out_parts).strip()
        return joined or None

    except (TranscriptsDisabled, NoTranscriptFound, RequestBlocked, VideoUnavailable):
        return None
    except Exception as e:
        log.warning("Caption fetch failed for %s: %s", video_id, e)
        return None


def whisper_transcribe(video_url: str, model_size: str = "base.en") -> str:
    """Download audio with yt-dlp and transcribe with faster-whisper."""
    try:
        import yt_dlp
    except ImportError as e:
        raise RuntimeError(
            f"Whisper fallback needs yt-dlp and faster-whisper: {e}"
        ) from e

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": str(tmp_path / "audio.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "socket_timeout": 30,
            "retries": 3,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "m4a",
                    "preferredquality": "0",
                }
            ],
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=True)
            base = ydl.prepare_filename(info)
            audio_path = Path(base).with_suffix(".m4a")
            if not audio_path.exists():
                candidates = list(tmp_path.glob("audio.*"))
                if not candidates:
                    raise RuntimeError("yt-dlp produced no audio file")
                audio_path = candidates[0]

            # Check 0-byte file
            if audio_path.stat().st_size == 0:
                raise RuntimeError(f"yt-dlp produced 0-byte audio file: {audio_path}")

        log.info("Transcribing with Whisper model %s (beam_size=1)", model_size)
        model = get_whisper_model(model_size)
        segments, _info = model.transcribe(str(audio_path), beam_size=1, vad_filter=True)
        return " ".join(seg.text.strip() for seg in segments).strip()


def get_transcript(
    video_url: str, video_id: str, whisper_model: str
) -> tuple[str, Source]:
    """Returns (text, source). Raises on total failure."""
    text = fetch_captions(video_id)
    if text:
        return text, "captions"
    log.info("No captions for %s, falling back to Whisper", video_id)
    text = whisper_transcribe(video_url, whisper_model)
    if not text:
        raise RuntimeError(f"Empty transcript for {video_id}")
    return text, "whisper"
