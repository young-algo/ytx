# src/ytx/cache.py
"""Singleton caches for Whisper model and YouTube client."""
from __future__ import annotations

import logging
from typing import Any

from googleapiclient.discovery import build

log = logging.getLogger(__name__)

_whisper_models: dict[str, Any] = {}
_youtube_clients: dict[str, Any] = {}


def get_whisper_model(model_size: str) -> Any:
    """Get cached WhisperModel, loading if needed. Keyed by model_size."""
    if model_size not in _whisper_models:
        log.info("Loading Whisper model %s (cache miss)", model_size)
        from faster_whisper import WhisperModel

        _whisper_models[model_size] = WhisperModel(
            model_size, device="cpu", compute_type="int8"
        )
    else:
        log.info("Using cached Whisper model %s", model_size)
    return _whisper_models[model_size]


def get_youtube_client(api_key: str) -> Any:
    """Get cached YouTube Data API client. Keyed by api_key."""
    if api_key not in _youtube_clients:
        log.info("Building YouTube client (cache miss)")
        _youtube_clients[api_key] = build(
            "youtube", "v3", developerKey=api_key, cache_discovery=False
        )
    return _youtube_clients[api_key]


def clear_cache() -> None:
    """Clear all caches. For tests."""
    _whisper_models.clear()
    _youtube_clients.clear()
