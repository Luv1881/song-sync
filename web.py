"""FastAPI web dashboard for monitoring and manual sync control."""

from __future__ import annotations

from fastapi import FastAPI, BackgroundTasks
from fastapi.responses import HTMLResponse

from database import get_recent_failures, get_recent_runs, init_db

app = FastAPI(title="Song Sync Dashboard")


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    runs = get_recent_runs(limit=20)
    failures = get_recent_failures(limit=30)

    runs_html = ""
    for r in runs:
        status_color = "#4caf50" if r["status"] == "success" else "#f44336"
        runs_html += f"""
        <tr>
            <td>{r['date']}</td>
            <td style="color: {status_color}; font-weight: bold">{r['status']}</td>
            <td>{r['apple_fetched']}</td>
            <td>{r['youtube_fetched']}</td>
            <td>{r['apple_to_youtube']}</td>
            <td>{r['youtube_to_apple']}</td>
            <td>{r['errors']}</td>
            <td>{r['finished_at'] or '—'}</td>
        </tr>"""

    failures_html = ""
    for f in failures:
        failures_html += f"""
        <tr>
            <td>{f['run_date']}</td>
            <td>{f['direction']}</td>
            <td>{f['title']}</td>
            <td>{f['artist']}</td>
            <td>{f['reason']}</td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html>
<head>
    <title>Song Sync Dashboard</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: -apple-system, system-ui, sans-serif; background: #0d1117; color: #c9d1d9; padding: 2rem; }}
        h1 {{ color: #58a6ff; margin-bottom: 0.5rem; }}
        h2 {{ color: #8b949e; margin: 2rem 0 1rem; }}
        table {{ border-collapse: collapse; width: 100%; margin-bottom: 2rem; }}
        th, td {{ padding: 0.75rem 1rem; text-align: left; border-bottom: 1px solid #21262d; }}
        th {{ background: #161b22; color: #8b949e; font-weight: 600; }}
        tr:hover {{ background: #161b22; }}
        .actions {{ margin: 1.5rem 0; }}
        button {{
            background: #238636; color: white; border: none; padding: 0.75rem 1.5rem;
            border-radius: 6px; cursor: pointer; font-size: 1rem; font-weight: 600;
        }}
        button:hover {{ background: #2ea043; }}
        .subtitle {{ color: #8b949e; margin-bottom: 2rem; }}
    </style>
</head>
<body>
    <h1>Song Sync</h1>
    <p class="subtitle">Apple Music ↔ YouTube Music</p>

    <div class="actions">
        <button onclick="fetch('/sync', {{method:'POST'}}).then(()=>location.reload())">
            Run Sync Now
        </button>
    </div>

    <h2>Recent Sync Runs</h2>
    <table>
        <thead><tr>
            <th>Date</th><th>Status</th><th>Apple</th><th>YouTube</th>
            <th>A→YT</th><th>YT→A</th><th>Errors</th><th>Finished</th>
        </tr></thead>
        <tbody>{runs_html if runs_html else '<tr><td colspan="8">No sync runs yet</td></tr>'}</tbody>
    </table>

    <h2>Recent Failures</h2>
    <table>
        <thead><tr>
            <th>Date</th><th>Direction</th><th>Title</th><th>Artist</th><th>Reason</th>
        </tr></thead>
        <tbody>{failures_html if failures_html else '<tr><td colspan="5">No failures recorded</td></tr>'}</tbody>
    </table>
</body>
</html>"""


@app.post("/sync")
def trigger_sync(bg: BackgroundTasks) -> dict:
    """Trigger an immediate sync in the background."""
    from services.apple_music import AppleMusicClient
    from services.youtube_music import YouTubeMusicClient
    from scheduler.daily_sync import run_sync
    import os

    def _run() -> None:
        apple = AppleMusicClient()
        youtube = YouTubeMusicClient()
        user_token = os.getenv("APPLE_USER_TOKEN", "")
        if user_token:
            apple.authenticate(user_token)
        youtube.authenticate()
        run_sync(apple, youtube, force=True)

    bg.add_task(_run)
    return {"status": "sync started"}


@app.get("/api/runs")
def api_runs() -> list[dict]:
    return get_recent_runs()


@app.get("/api/failures")
def api_failures() -> list[dict]:
    return get_recent_failures()
