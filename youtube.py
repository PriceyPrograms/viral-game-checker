"""Check how the leading games are doing on YouTube and add that to scores.json.

Usage: YOUTUBE_API_KEY=... python3 youtube.py state.sqlite scores.json
YouTube allows 100 searches a day, so 20 games are checked every 6 hours.
"""
import json
import os
import re
import sqlite3
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone

from collector import request_json

API = "https://www.googleapis.com/youtube/v3/"
GAMES = 20
EVERY_HOURS = 6
WINDOW_HOURS = 48   # look at videos published this recently
KEEP_DAYS = 28


def call(key, name, **params):
    return request_json(f"{API}{name}?{urllib.parse.urlencode(params)}", {"X-Goog-Api-Key": key})


def words(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def check_game(key, name, now):
    """Return (videos, views) for the most-viewed recent gaming videos naming the game."""
    since = (now - timedelta(hours=WINDOW_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = call(key, "search", part="id", type="video", videoCategoryId=20, order="viewCount",
                 maxResults=50, publishedAfter=since, q=f'"{name}"')
    ids = [item["id"]["videoId"] for item in found.get("items", [])]
    if not ids:
        return 0, 0
    items = call(key, "videos", part="snippet,statistics", id=",".join(ids), maxResults=50)["items"]
    wanted = f" {words(name)} "
    # Search also returns loosely related videos, so keep those that name the game.
    views = [int(v["statistics"].get("viewCount", 0)) for v in items
             if wanted in f" {words(' '.join([v['snippet']['title'], *v['snippet'].get('tags', [])]))} "]
    return len(views), sum(views)


def update(db, report, key, now):
    db.execute("CREATE TABLE IF NOT EXISTS youtube(ts INTEGER, game_id INTEGER, videos INTEGER, "
               "views INTEGER, PRIMARY KEY(game_id, ts)) WITHOUT ROWID")
    ts = int(now.timestamp())
    last = db.execute("SELECT max(ts) FROM youtube").fetchone()[0] or 0
    # Allow a few minutes' slack, since the timer is not exact.
    if key and ts - last >= EVERY_HOURS * 3600 - 600:
        for game in [g for g in report["games"] if g["tests"]["audience"]][:GAMES]:
            videos, views = check_game(key, game["name"], now)
            with db:
                db.execute("INSERT INTO youtube VALUES(?,?,?,?)",
                           (ts, game["game_id"], videos, views))
        with db:
            db.execute("DELETE FROM youtube WHERE ts<?", (ts - KEEP_DAYS * 86400,))
    for game in report["games"]:
        row = db.execute("SELECT ts, videos, views FROM youtube WHERE game_id=? AND ts>=? "
                         "ORDER BY ts DESC LIMIT 1", (game["game_id"], ts - 2 * 86400)).fetchone()
        game["youtube"] = dict(zip(("ts", "videos", "views"), row)) if row else None


def main(state, scores):
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        print("YOUTUBE_API_KEY is not set, so YouTube was not checked.")
    with open(scores) as f:
        report = json.load(f)
    db = sqlite3.connect(state)
    update(db, report, key, datetime.now(timezone.utc))
    with open(scores, "w") as f:
        json.dump(report, f)
    print(f"{sum(g['youtube'] is not None for g in report['games'])} games have YouTube numbers.")


if __name__ == "__main__":
    main(*sys.argv[1:3])
