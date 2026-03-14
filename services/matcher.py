"""Fuzzy song matching across platforms."""

from __future__ import annotations

import logging

from thefuzz import fuzz

from database import cache_song, get_cached_platform_id
from models import Song

logger = logging.getLogger("sync.matcher")

_TITLE_THRESHOLD = 75
_ARTIST_THRESHOLD = 70
_DURATION_TOLERANCE = 10  # seconds


def compute_diff(
    apple_songs: list[Song], youtube_songs: list[Song]
) -> tuple[list[Song], list[Song]]:
    """Return (apple_only, youtube_only) based on fingerprint comparison."""
    apple_fps = {s.fingerprint: s for s in apple_songs}
    youtube_fps = {s.fingerprint: s for s in youtube_songs}

    apple_only_keys = set(apple_fps.keys()) - set(youtube_fps.keys())
    youtube_only_keys = set(youtube_fps.keys()) - set(apple_fps.keys())

    apple_only = [apple_fps[k] for k in apple_only_keys]
    youtube_only = [youtube_fps[k] for k in youtube_only_keys]

    logger.info(
        "Diff: %d apple-only, %d youtube-only, %d shared",
        len(apple_only),
        len(youtube_only),
        len(set(apple_fps.keys()) & set(youtube_fps.keys())),
    )
    return apple_only, youtube_only


def find_best_match(
    song: Song, candidates: list[dict], target_source: str
) -> str | None:
    """Pick the best match from search results using fuzzy scoring.

    candidates: raw API result dicts with title/artist/duration fields.
    Returns the platform_id of the best match, or None.
    """
    cached = get_cached_platform_id(song.fingerprint, target_source)
    if cached:
        logger.debug("Cache hit for %s on %s", song.fingerprint, target_source)
        return cached

    best_id: str | None = None
    best_score = 0

    for c in candidates:
        c_title = c.get("title", c.get("name", ""))
        c_artists = c.get("artists", [])
        c_artist = c_artists[0].get("name", "") if c_artists else c.get("artistName", "")

        title_score = fuzz.token_sort_ratio(song.title.lower(), c_title.lower())
        artist_score = fuzz.token_sort_ratio(song.artist.lower(), c_artist.lower())

        if title_score < _TITLE_THRESHOLD or artist_score < _ARTIST_THRESHOLD:
            continue

        # Duration bonus
        c_duration = c.get("duration_seconds", 0)
        if c_duration and song.duration:
            duration_diff = abs(song.duration - c_duration)
            duration_bonus = max(0, 10 - duration_diff) if duration_diff <= _DURATION_TOLERANCE else 0
        else:
            duration_bonus = 0

        score = title_score + artist_score + duration_bonus
        if score > best_score:
            best_score = score
            best_id = c.get("videoId", c.get("id", ""))

    if best_id:
        cache_song(
            song.fingerprint,
            target_source,
            best_id,
            song.title,
            song.artist,
            song.album,
        )

    return best_id
