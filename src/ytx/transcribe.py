"""Get a transcript for a video, preferring captions, falling back to Whisper."""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Literal

log = logging.getLogger(__name__)

Source = Literal["captions", "whisper"]


def fetch_captions(video_id: str) -> str | None:
    """Pull captions via youtube-transcript-api. Returns plain text or None."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        from youtube_transcript_api._errors import (
            NoTranscriptFound,
            RequestBlocked,
            TranscriptsDisabled,
            VideoUnavailable,
        )
    except ImportError:
        log.warning("youtube-transcript-api not available")
        return None

    try:
        # Prefer manually-created English; fall back to auto-generated; then translate
        api = YouTubeTranscriptApi()
        if hasattr(api, "list"):
            tlist = api.list(video_id)
        else:
            tlist = YouTubeTranscriptApi.list_transcripts(video_id)

        try:
            try:
                t = tlist.find_manually_created_transcript(["en", "en-US", "en-GB"])
            except Exception:
                try:
                    t = tlist.find_generated_transcript(["en", "en-US", "en-GB"])
                except Exception:
                    available = list(tlist)
                    if not available:
                        return None
                    t = available[0]
                    if getattr(t, "is_translatable", False):
                        t = t.translate("en")
            data = t.fetch()
        except AttributeError:
            # Older API surface
            data = YouTubeTranscriptApi.get_transcript(
                video_id, languages=["en", "en-US", "en-GB"]
            )

        # Normalize: list of dicts {text, start, duration} OR list of objects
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
        from faster_whisper import WhisperModel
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
            # postprocessor changes extension
            audio_path = Path(base).with_suffix(".m4a")
            if not audio_path.exists():
                # fallback to whatever was downloaded
                candidates = list(tmp_path.glob("audio.*"))
                if not candidates:
                    raise RuntimeError("yt-dlp produced no audio file")
                audio_path = candidates[0]

        log.info("Loading Whisper model %s", model_size)
        # device="cpu" + int8 is the right default on Mac (no MPS support in CT2)
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(str(audio_path), beam_size=5, vad_filter=True)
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
