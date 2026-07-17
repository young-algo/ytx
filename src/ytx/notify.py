"""macOS user notifications via osascript."""
from __future__ import annotations

import logging
import subprocess

log = logging.getLogger(__name__)


def _sanitize(s: str) -> str:
    """Strip dangerous chars for AppleScript: newlines, backticks, semicolons, control chars."""
    s = s.replace("\n", " ").replace("\r", " ").replace("`", "'").replace(";", ",")
    s = "".join(c for c in s if c.isprintable() or c in " ")
    return s


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def notify(title: str, message: str) -> None:
    title = _sanitize(title)
    message = _sanitize(message)
    # Truncate by character count (Python str is char-based), not bytes
    if len(message) > 80:
        message = message[:77] + "..."
    if len(title) > 80:
        title = title[:77] + "..."
    script = f'display notification "{_esc(message)}" with title "{_esc(title)}"'
    try:
        subprocess.run(
            ["osascript", "-e", script],
            check=False,
            timeout=5,
            capture_output=True,
        )
    except Exception as e:
        log.warning("Notification failed: %s", e)
