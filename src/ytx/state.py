"""Tracks which video IDs we've already processed."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)


class State:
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
        self._data.setdefault("seen_video_ids", [])

    @property
    def seen(self) -> set[str]:
        return set(self._data["seen_video_ids"])

    def mark_seen(self, video_id: str) -> None:
        ids = set(self._data["seen_video_ids"])
        if video_id in ids:
            return
        ids.add(video_id)
        self._data["seen_video_ids"] = sorted(ids)
        self._save()

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2))
        tmp.replace(self.path)
