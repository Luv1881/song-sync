"""Apple Music API client using MusicKit Web API."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import requests

from config import settings
from models import Song

logger = logging.getLogger("sync.apple")

_BASE_URL = "https://api.music.apple.com"
_TOKEN_LIFETIME = timedelta(hours=12)
_PAGE_LIMIT = 100
_MAX_RETRIES = 3


class AppleMusicClient:
    def __init__(self) -> None:
        self._developer_token: str = ""
        self._token_expiry: datetime = datetime.min.replace(tzinfo=timezone.utc)
        self._user_token: str = ""
        self._session = requests.Session()

    def authenticate(self, user_token: str) -> None:
        """Set the user token (obtained via MusicKit JS or manual flow)."""
        self._user_token = user_token
        self._ensure_developer_token()

    def _ensure_developer_token(self) -> None:
        now = datetime.now(timezone.utc)
        if self._developer_token and now < self._token_expiry:
            return

        key_path = Path(settings.apple_private_key_path)
        if not key_path.exists():
            raise FileNotFoundError(
                f"Apple MusicKit private key not found: {key_path}. "
                "Download it from https://developer.apple.com/account/resources/authkeys/list"
            )

        private_key = key_path.read_text()
        now = datetime.now(timezone.utc)
        self._token_expiry = now + _TOKEN_LIFETIME

        self._developer_token = jwt.encode(
            {
                "iss": settings.apple_team_id,
                "iat": int(now.timestamp()),
                "exp": int(self._token_expiry.timestamp()),
            },
            private_key,
            algorithm="ES256",
            headers={
                "alg": "ES256",
                "kid": settings.apple_key_id,
            },
        )

    def _headers(self) -> dict[str, str]:
        self._ensure_developer_token()
        h = {"Authorization": f"Bearer {self._developer_token}"}
        if self._user_token:
            h["Music-User-Token"] = self._user_token
        return h

    def _request(
        self, method: str, path: str, **kwargs
    ) -> dict:
        url = f"{_BASE_URL}{path}"
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                resp = self._session.request(
                    method, url, headers=self._headers(), timeout=30, **kwargs
                )
                if resp.status_code == 429:
                    wait = int(resp.headers.get("Retry-After", 2**attempt))
                    logger.warning("Apple rate limit hit, waiting %ds", wait)
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                if resp.status_code == 204:
                    return {}
                return resp.json()
            except requests.RequestException as exc:
                if attempt == _MAX_RETRIES:
                    raise
                wait = 2**attempt
                logger.warning(
                    "Apple request failed (attempt %d/%d): %s — retrying in %ds",
                    attempt,
                    _MAX_RETRIES,
                    exc,
                    wait,
                )
                time.sleep(wait)
        return {}

    def get_library_songs(self) -> list[Song]:
        """Fetch all songs in the user's library."""
        songs: list[Song] = []
        offset = 0

        while True:
            data = self._request(
                "GET",
                f"/v1/me/library/songs?limit={_PAGE_LIMIT}&offset={offset}",
            )
            items = data.get("data", [])
            if not items:
                break

            for item in items:
                song = _parse_library_song(item)
                if song:
                    songs.append(song)

            offset += _PAGE_LIMIT
            if not data.get("next"):
                break

        logger.info("Apple Music: fetched %d library songs", len(songs))
        return songs

    def search_song(self, title: str, artist: str) -> str | None:
        """Search catalog and return the best matching song ID."""
        query = f"{title} {artist}"
        data = self._request(
            "GET",
            f"/v1/catalog/{settings.apple_storefront}/search",
            params={"term": query, "types": "songs", "limit": 5},
        )
        results = data.get("results", {}).get("songs", {}).get("data", [])
        if not results:
            return None

        # Return first result — caller can do fuzzy matching
        return results[0].get("id")

    def add_to_library(self, catalog_ids: list[str]) -> None:
        """Add catalog songs to the user's library."""
        if not catalog_ids:
            return
        # Apple allows batching up to 25 IDs
        for i in range(0, len(catalog_ids), 25):
            batch = catalog_ids[i : i + 25]
            ids_param = ",".join(batch)
            self._request(
                "POST",
                f"/v1/me/library?ids[songs]={ids_param}",
            )
            logger.info("Apple Music: added %d songs to library", len(batch))


def _parse_library_song(item: dict) -> Song | None:
    attrs = item.get("attributes", {})
    title = attrs.get("name", "")
    artist = attrs.get("artistName", "")
    if not title or not artist:
        return None

    return Song(
        title=title,
        artist=artist,
        album=attrs.get("albumName", ""),
        duration=attrs.get("durationInMillis", 0) // 1000,
        source="apple",
        platform_id=item.get("id", ""),
    )
