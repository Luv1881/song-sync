from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Generator

from config import settings


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sync_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'running',
                apple_fetched INTEGER DEFAULT 0,
                youtube_fetched INTEGER DEFAULT 0,
                apple_to_youtube INTEGER DEFAULT 0,
                youtube_to_apple INTEGER DEFAULT 0,
                errors INTEGER DEFAULT 0,
                started_at TEXT NOT NULL,
                finished_at TEXT
            );

            CREATE TABLE IF NOT EXISTS song_cache (
                fingerprint TEXT NOT NULL,
                source TEXT NOT NULL,
                platform_id TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                album TEXT DEFAULT '',
                cached_at TEXT NOT NULL,
                PRIMARY KEY (fingerprint, source)
            );

            CREATE TABLE IF NOT EXISTS sync_failures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date TEXT NOT NULL,
                direction TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


@contextmanager
def get_connection() -> Generator[sqlite3.Connection, None, None]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def has_run_today() -> bool:
    today = date.today().isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM sync_runs WHERE date = ? AND status = 'success'",
            (today,),
        ).fetchone()
        return row is not None


def start_run() -> int:
    now = datetime.now(timezone.utc).isoformat()
    today = date.today().isoformat()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO sync_runs (date, status, started_at) VALUES (?, 'running', ?)",
            (today, now),
        )
        return cur.lastrowid  # type: ignore[return-value]


def finish_run(
    run_id: int,
    *,
    status: str,
    apple_fetched: int = 0,
    youtube_fetched: int = 0,
    apple_to_youtube: int = 0,
    youtube_to_apple: int = 0,
    errors: int = 0,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """UPDATE sync_runs
               SET status = ?, apple_fetched = ?, youtube_fetched = ?,
                   apple_to_youtube = ?, youtube_to_apple = ?,
                   errors = ?, finished_at = ?
               WHERE id = ?""",
            (
                status,
                apple_fetched,
                youtube_fetched,
                apple_to_youtube,
                youtube_to_apple,
                errors,
                now,
                run_id,
            ),
        )


def log_failure(
    run_date: str, direction: str, title: str, artist: str, reason: str
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO sync_failures (run_date, direction, title, artist, reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (run_date, direction, title, artist, reason, now),
        )


def cache_song(
    fingerprint: str, source: str, platform_id: str, title: str, artist: str, album: str
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO song_cache
               (fingerprint, source, platform_id, title, artist, album, cached_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (fingerprint, source, platform_id, title, artist, album, now),
        )


def get_cached_platform_id(fingerprint: str, source: str) -> str | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT platform_id FROM song_cache WHERE fingerprint = ? AND source = ?",
            (fingerprint, source),
        ).fetchone()
        return row["platform_id"] if row else None


def get_recent_runs(limit: int = 30) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_recent_failures(limit: int = 50) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM sync_failures ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
