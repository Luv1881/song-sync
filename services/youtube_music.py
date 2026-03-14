"""YouTube Music client using ytmusicapi."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ytmusicapi import YTMusic

from config import settings
from models import Song

logger = logging.getLogger("sync.youtube")

_MAX_RETRIES = 3


class YouTubeMusicClient:
    def __init__(self) -> None:
        self._client: YTMusic | None = None

    def authenticate(self) -> None:
        auth_path = Path(settings.ytmusic_auth_path)
        if not auth_path.exists():
            raise FileNotFoundError(
                f"YouTube Music auth file not found: {auth_path}. "
                "Run: ytmusicapi oauth  — and follow the prompts."
            )
        self._client = YTMusic(str(auth_path))
        logger.info("YouTube Music: authenticated")

    @property
    def client(self) -> YTMusic:
        if self._client is None:
            raise RuntimeError("YouTube Music client not authenticated. Call authenticate() first.")
        return self._client

    def get_liked_songs(self, limit: int = 5000) -> list[Song]:
        """Fetch liked songs playlist."""
        songs: list[Song] = []

        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                playlist = self.client.get_liked_songs(limit=limit)
                break
            except Exception as exc:
                if attempt == _MAX_RETRIES:
                    raise
                wait = 2**attempt
                logger.warning(
                    "YouTube fetch failed (attempt %d/%d): %s — retrying in %ds",
                    attempt,
                    _MAX_RETRIES,
                    exc,
                    wait,
                )
                time.sleep(wait)
        else:
            return songs

        for track in playlist.get("tracks", []):
            song = _parse_track(track)
            if song:
                songs.append(song)

        logger.info("YouTube Music: fetched %d liked songs", len(songs))
        return songs

    def search_song(self, title: str, artist: str) -> str | None:
        """Search and return the best matching video ID."""
        query = f"{title} {artist}"
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                results = self.client.search(query, filter="songs", limit=5)
                break
            except Exception as exc:
                if attempt == _MAX_RETRIES:
                    logger.error("YouTube search failed after retries: %s", exc)
                    return None
                time.sleep(2**attempt)
        else:
            return None

        if not results:
            return None

        return results[0].get("videoId")

    def like_song(self, video_id: str) -> None:
        """Add a song to liked songs."""
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                self.client.rate_song(video_id, "LIKE")
                return
            except Exception as exc:
                if attempt == _MAX_RETRIES:
                    raise
                time.sleep(2**attempt)


def _parse_track(track: dict) -> Song | None:
    title = track.get("title", "")
    artists = track.get("artists", [])
    artist = artists[0].get("name", "") if artists else ""

    if not title or not artist:
        return None

    album_info = track.get("album")
    album = album_info.get("name", "") if album_info else ""

    duration = track.get("duration_seconds", 0)
    if not duration:
        duration = _parse_duration(track.get("duration", ""))

    return Song(
        title=title,
        artist=artist,
        album=album,
        duration=duration,
        source="youtube",
        platform_id=track.get("videoId", ""),
    )


def _parse_duration(duration_str: str) -> int:
    """Parse 'M:SS' or 'H:MM:SS' to seconds."""
    if not duration_str:
        return 0
    parts = duration_str.split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    except ValueError:
        return 0
    return 0
