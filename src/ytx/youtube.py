"""YouTube Data API v3 playlist enumeration."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from googleapiclient.errors import HttpError
from googleapiclient.discovery import build


def slugify(text: str, max_len: int = 60) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    return text[:max_len].rstrip("-") or "untitled"


@dataclass
class VideoMeta:
    video_id: str
    title: str
    channel: str
    published_at: datetime
    description: str
    url: str

    @property
    def title_slug(self) -> str:
        return slugify(self.title)

    @property
    def channel_slug(self) -> str:
        return slugify(self.channel, max_len=30)


def _parse_dt(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


class PlaylistFetchError(RuntimeError):
    """Raised when playlist enumeration fails with a user-safe message."""


def _http_error_message(e: HttpError, playlist_id: str) -> str:
    status = getattr(getattr(e, "resp", None), "status", None)
    reason = ""
    try:
        details = getattr(e, "error_details", None) or []
        if details:
            reason = details[0].get("reason") or ""
    except Exception:
        reason = ""

    if status == 404 and reason == "playlistNotFound":
        return (
            f"Playlist {playlist_id!r} was not found. Confirm the .env "
            "YTX_PLAYLIST_ID is a normal public/unlisted playlist ID and not "
            "a private playlist, Watch Later, channel ID, or video ID."
        )
    if status:
        return f"YouTube API returned HTTP {status} while fetching playlist {playlist_id!r}."
    return f"YouTube API failed while fetching playlist {playlist_id!r}."


def fetch_video_metadata(api_key: str, video_id: str) -> VideoMeta:
    """Fetch metadata for a single video via videos.list (no playlist required)."""
    yt = build("youtube", "v3", developerKey=api_key, cache_discovery=False)
    try:
        resp = yt.videos().list(part="snippet", id=video_id).execute()
    except HttpError as e:
        status = getattr(getattr(e, "resp", None), "status", None)
        if status == 404:
            raise PlaylistFetchError(
                f"Video {video_id!r} was not found (private, deleted, or bad ID)."
            ) from None
        raise PlaylistFetchError(
            f"YouTube API returned HTTP {status} while fetching video {video_id!r}."
        ) from None

    items = resp.get("items", [])
    if not items:
        raise PlaylistFetchError(
            f"Video {video_id!r} was not found (private, deleted, or bad ID)."
        )
    sn = items[0]["snippet"]
    return VideoMeta(
        video_id=video_id,
        title=sn.get("title", "(untitled)"),
        channel=sn.get("channelTitle") or "Unknown",
        published_at=(
            _parse_dt(sn["publishedAt"]) if sn.get("publishedAt")
            else datetime.now().astimezone()
        ),
        description=sn.get("description", ""),
        url=f"https://www.youtube.com/watch?v={video_id}",
    )


def fetch_playlist_items(api_key: str, playlist_id: str) -> list[VideoMeta]:
    """Return all items in a playlist, newest-first based on the playlist order."""
    yt = build("youtube", "v3", developerKey=api_key, cache_discovery=False)
    items: list[VideoMeta] = []
    page_token: str | None = None
    while True:
        try:
            resp = yt.playlistItems().list(
                part="snippet,contentDetails",
                playlistId=playlist_id,
                maxResults=50,
                pageToken=page_token,
            ).execute()
        except HttpError as e:
            raise PlaylistFetchError(_http_error_message(e, playlist_id)) from None

        for it in resp.get("items", []):
            sn = it.get("snippet", {})
            cd = it.get("contentDetails", {})
            vid = cd.get("videoId") or sn.get("resourceId", {}).get("videoId")
            if not vid:
                continue
            # Skip private/deleted items
            if sn.get("title") in ("Private video", "Deleted video"):
                continue
            published = cd.get("videoPublishedAt") or sn.get("publishedAt")
            items.append(
                VideoMeta(
                    video_id=vid,
                    title=sn.get("title", "(untitled)"),
                    channel=(
                        sn.get("videoOwnerChannelTitle")
                        or sn.get("channelTitle", "")
                        or "Unknown"
                    ),
                    published_at=_parse_dt(published) if published else datetime.now().astimezone(),
                    description=sn.get("description", ""),
                    url=f"https://www.youtube.com/watch?v={vid}",
                )
            )

        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return items
