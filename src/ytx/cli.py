"""ytx command-line interface."""
from __future__ import annotations

import functools
import logging
import re
import shutil
import subprocess
from pathlib import Path

import typer
from rich.console import Console
from rich.logging import RichHandler

from .config import get_settings
from .run import process_single_url, run_once
from .youtube import PlaylistFetchError

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="YouTube playlist → cleaned markdown transcripts.",
)

console = Console()

LABEL = "com.user.ytx"

_VIDEO_ID_RE = re.compile(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})")


def _parse_video_id(url: str) -> str:
    m = _VIDEO_ID_RE.search(url)
    if not m:
        raise typer.BadParameter(
            f"Could not extract a video ID from {url!r}. "
            "Expected a URL like https://www.youtube.com/watch?v=… or https://youtu.be/…"
        )
    return m.group(1)


def _setup_logging(verbose: bool) -> None:
    if logging.getLogger().hasHandlers():
        logging.getLogger().setLevel(logging.DEBUG if verbose else logging.INFO)
        return
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(console=console, rich_tracebacks=True, markup=False, show_path=False)],
    )
    logging.getLogger("googleapiclient.discovery").setLevel(logging.WARNING)


def handle_fetch_error(func):
    """Decorator to handle PlaylistFetchError with user-friendly message."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except PlaylistFetchError as e:
            console.print(f"[red]YouTube API failed:[/red] {e}")
            raise typer.Exit(1)
    return wrapper


@app.command()
@handle_fetch_error
def run(verbose: bool = typer.Option(False, "-v", "--verbose")) -> None:
    """Poll the playlist once and process any new videos."""
    _setup_logging(verbose)
    n = run_once(get_settings())
    console.print(f"[green]Done.[/green] Processed {n} new video(s).")


@app.command()
@handle_fetch_error
def single(
    url: str = typer.Argument(..., help="YouTube video URL (watch, youtu.be, or shorts)"),
    verbose: bool = typer.Option(False, "-v", "--verbose"),
) -> None:
    """Transcribe and clean a single YouTube video URL (no playlist required)."""
    _setup_logging(verbose)
    video_id = _parse_video_id(url)
    out = process_single_url(get_settings(), video_id)
    console.print(f"[green]Done.[/green] Wrote {out}")


@app.command()
@handle_fetch_error
def backfill(verbose: bool = typer.Option(False, "-v", "--verbose")) -> None:
    """Process every video in the playlist, including ones already seen."""
    _setup_logging(verbose)
    n = run_once(get_settings(), force=True)
    console.print(f"[green]Done.[/green] Processed {n} video(s).")


@app.command()
def doctor() -> None:
    """Verify config, API keys, and playlist access."""
    _setup_logging(False)
    s = get_settings()
    console.print(f"output_dir: {s.output_dir}")
    console.print(f"state_dir:  {s.state_dir}")
    console.print(f"playlist:   {s.playlist_id}")
    console.print(f"claude:     {s.claude_model}")
    console.print(f"whisper:    {s.whisper_model}")

    from .youtube import fetch_playlist_items
    try:
        items = fetch_playlist_items(s.youtube_api_key, s.playlist_id)
        console.print(f"[green]✓[/green] YouTube API: {len(items)} items in playlist")
    except Exception as e:
        console.print(f"[red]✗[/red] YouTube API failed: {e}")
        raise typer.Exit(1)

    import anthropic
    try:
        client = anthropic.Anthropic(api_key=s.anthropic_api_key)
        client.messages.create(
            model=s.claude_model,
            max_tokens=10,
            messages=[{"role": "user", "content": "say ok"}],
        )
        console.print("[green]✓[/green] Anthropic API: reachable")
    except Exception as e:
        console.print(f"[red]✗[/red] Anthropic API failed: {e}")
        raise typer.Exit(1)


@app.command("install-launchd")
def install_launchd(
    interval: int = typer.Option(120, help="Polling interval in seconds (min 60)"),
) -> None:
    """Install and start the launchd agent."""
    if interval < 60:
        console.print("[yellow]Warning:[/yellow] interval below 60s is wasteful; clamping to 60.")
        interval = 60

    project_dir = Path.cwd().resolve()
    if not (project_dir / "pyproject.toml").exists():
        console.print(
            "[red]Run this from the ytx project directory "
            "(the one with pyproject.toml).[/red]"
        )
        raise typer.Exit(1)

    uv = shutil.which("uv")
    if not uv:
        console.print("[red]`uv` not found in PATH.[/red] Install: https://docs.astral.sh/uv/")
        raise typer.Exit(1)

    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    log_dir = Path.home() / "Library" / "Logs" / "ytx"
    log_dir.mkdir(parents=True, exist_ok=True)

    path_env = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{uv}</string>
    <string>run</string>
    <string>ytx</string>
    <string>run</string>
  </array>
  <key>WorkingDirectory</key>
  <string>{project_dir}</string>
  <key>StartInterval</key>
  <integer>{interval}</integer>
  <key>RunAtLoad</key>
  <true/>
  <key>StandardOutPath</key>
  <string>{log_dir}/ytx.out.log</string>
  <key>StandardErrorPath</key>
  <string>{log_dir}/ytx.err.log</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>{path_env}</string>
  </dict>
  <key>ProcessType</key>
  <string>Background</string>
</dict>
</plist>
"""
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    plist_path.write_text(plist)

    subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
    result = subprocess.run(
        ["launchctl", "load", "-w", str(plist_path)], capture_output=True, text=True
    )

    console.print(f"[green]Installed[/green] {plist_path}")
    console.print(f"  Polling every {interval}s")
    console.print(f"  Logs:    {log_dir}/")
    console.print(f"  Status:  launchctl list | grep {LABEL}")
    if result.returncode != 0:
        console.print(f"[yellow]launchctl load:[/yellow] {result.stderr.strip()}")


@app.command("uninstall-launchd")
def uninstall_launchd() -> None:
    """Stop and remove the launchd agent."""
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    if not plist_path.exists():
        console.print("[yellow]Not installed.[/yellow]")
        return
    subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
    plist_path.unlink()
    console.print(f"[green]Removed[/green] {plist_path}")


if __name__ == "__main__":
    app()
