"""Song Sync — Daily Apple Music ↔ YouTube Music synchronization."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from config import settings
from database import init_db
from scheduler.daily_sync import run_sync
from services.apple_music import AppleMusicClient
from services.youtube_music import YouTubeMusicClient


def _setup_logging() -> None:
    log_dir = Path(settings.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(log_dir / "sync.log")
    file_handler.setFormatter(fmt)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(fmt)

    root = logging.getLogger("sync")
    root.setLevel(logging.INFO)
    root.addHandler(file_handler)
    root.addHandler(console_handler)


def _build_clients() -> tuple[AppleMusicClient, YouTubeMusicClient]:
    apple = AppleMusicClient()
    youtube = YouTubeMusicClient()

    # Apple Music needs a user token — read from env or prompt
    import os

    user_token = os.getenv("APPLE_USER_TOKEN", "")
    if not user_token:
        print(
            "Warning: APPLE_USER_TOKEN not set. Apple Music sync will fail.\n"
            "See SETUP.md for instructions on obtaining a user token."
        )
    else:
        apple.authenticate(user_token)

    youtube.authenticate()
    return apple, youtube


def _do_sync(apple: AppleMusicClient, youtube: YouTubeMusicClient) -> None:
    try:
        stats = run_sync(apple, youtube)
        if stats.get("skipped"):
            logging.getLogger("sync").info("Daily sync skipped (already ran today)")
        else:
            _send_notification(stats)
    except Exception:
        logging.getLogger("sync").exception("Sync job failed")


def _send_notification(stats: dict) -> None:
    """Send optional Discord webhook notification."""
    if not settings.discord_webhook_url:
        return

    import requests

    msg = (
        f"**Song Sync Complete**\n"
        f"Apple fetched: {stats['apple_fetched']}\n"
        f"YouTube fetched: {stats['youtube_fetched']}\n"
        f"Apple → YouTube: {stats['apple_to_youtube']}\n"
        f"YouTube → Apple: {stats['youtube_to_apple']}\n"
        f"Errors: {stats['errors']}"
    )
    try:
        requests.post(
            settings.discord_webhook_url,
            json={"content": msg},
            timeout=10,
        )
    except Exception as exc:
        logging.getLogger("sync").warning("Discord notification failed: %s", exc)


def main() -> None:
    parser = argparse.ArgumentParser(description="Apple Music ↔ YouTube Music Sync")
    parser.add_argument(
        "--now", action="store_true", help="Run sync immediately and exit"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force sync even if already ran today",
    )
    parser.add_argument(
        "--server",
        action="store_true",
        help="Start the FastAPI dashboard server",
    )
    args = parser.parse_args()

    _setup_logging()
    init_db()
    logger = logging.getLogger("sync")

    if args.server:
        import uvicorn
        from web import app  # noqa: F811

        logger.info("Starting web dashboard on http://localhost:8000")
        uvicorn.run(app, host="0.0.0.0", port=8000)
        return

    apple, youtube = _build_clients()

    if args.now:
        logger.info("Running immediate sync (force=%s)", args.force)
        stats = run_sync(apple, youtube, force=args.force)
        if not stats.get("skipped"):
            _send_notification(stats)
        sys.exit(0)

    logger.info(
        "Scheduling daily sync at %s %s", settings.sync_time, settings.sync_timezone
    )
    scheduler = BlockingScheduler()
    scheduler.add_job(
        _do_sync,
        CronTrigger(
            hour=settings.sync_hour,
            minute=settings.sync_minute,
            timezone=settings.sync_timezone,
        ),
        args=[apple, youtube],
        id="daily_sync",
        name="Daily Music Sync",
        max_instances=1,
        misfire_grace_time=3600,
    )

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped")


if __name__ == "__main__":
    main()
