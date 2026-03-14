"""Core sync orchestrator — runs the full two-way sync."""

from __future__ import annotations

import logging
from datetime import date

from database import finish_run, has_run_today, log_failure, start_run
from models import Song
from services.apple_music import AppleMusicClient
from services.matcher import compute_diff
from services.youtube_music import YouTubeMusicClient

logger = logging.getLogger("sync.engine")


def run_sync(
    apple: AppleMusicClient,
    youtube: YouTubeMusicClient,
    *,
    force: bool = False,
) -> dict:
    """Execute a full two-way sync. Returns a stats dict."""

    if not force and has_run_today():
        logger.info("Sync already completed today — skipping")
        return {"skipped": True}

    run_id = start_run()
    today = date.today().isoformat()
    errors = 0

    try:
        logger.info("Fetching Apple Music library…")
        apple_songs = apple.get_library_songs()

        logger.info("Fetching YouTube Music liked songs…")
        youtube_songs = youtube.get_liked_songs()

        apple_only, youtube_only = compute_diff(apple_songs, youtube_songs)

        a2y_count = 0
        for song in apple_only:
            try:
                video_id = youtube.search_song(song.title, song.artist)
                if video_id:
                    youtube.like_song(video_id)
                    a2y_count += 1
                    logger.info("Apple→YT: liked '%s' by %s", song.title, song.artist)
                else:
                    log_failure(today, "apple_to_youtube", song.title, song.artist, "no match found")
                    logger.warning("Apple→YT: no match for '%s' by %s", song.title, song.artist)
            except Exception as exc:
                errors += 1
                log_failure(today, "apple_to_youtube", song.title, song.artist, str(exc))
                logger.error("Apple→YT error for '%s': %s", song.title, exc)

        y2a_count = 0
        for song in youtube_only:
            try:
                catalog_id = apple.search_song(song.title, song.artist)
                if catalog_id:
                    apple.add_to_library([catalog_id])
                    y2a_count += 1
                    logger.info("YT→Apple: added '%s' by %s", song.title, song.artist)
                else:
                    log_failure(today, "youtube_to_apple", song.title, song.artist, "no match found")
                    logger.warning("YT→Apple: no match for '%s' by %s", song.title, song.artist)
            except Exception as exc:
                errors += 1
                log_failure(today, "youtube_to_apple", song.title, song.artist, str(exc))
                logger.error("YT→Apple error for '%s': %s", song.title, exc)

        stats = {
            "skipped": False,
            "apple_fetched": len(apple_songs),
            "youtube_fetched": len(youtube_songs),
            "apple_to_youtube": a2y_count,
            "youtube_to_apple": y2a_count,
            "errors": errors,
        }

        finish_run(
            run_id,
            status="success",
            apple_fetched=len(apple_songs),
            youtube_fetched=len(youtube_songs),
            apple_to_youtube=a2y_count,
            youtube_to_apple=y2a_count,
            errors=errors,
        )

        logger.info(
            "Sync complete — Apple: %d, YouTube: %d, A→Y: %d, Y→A: %d, errors: %d",
            len(apple_songs),
            len(youtube_songs),
            a2y_count,
            y2a_count,
            errors,
        )
        return stats

    except Exception as exc:
        logger.exception("Sync failed: %s", exc)
        finish_run(run_id, status="failed", errors=errors + 1)
        raise
