"""Take one snapshot of live Twitch streams and add it to a SQLite history file.

Usage: TWITCH_CLIENT_ID=... TWITCH_CLIENT_SECRET=... python3 collector.py state.sqlite
Only the Python standard library is needed.
"""
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone

TOKEN_URL = "https://id.twitch.tv/oauth2/token"
STREAMS_URL = "https://api.twitch.tv/helix/streams"

MIN_VIEWERS = 5          # streams below this are ignored
BIG_STREAMER = 1000      # viewers needed to count as a big streamer
MIN_GAME_VIEWERS = 200   # smaller games are left out of the per-game history
MAX_PAGES = 1000         # safety stop
KEEP_DAYS = 35

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots(
  ts INTEGER PRIMARY KEY, streams INTEGER, pages INTEGER, complete INTEGER);
CREATE TABLE IF NOT EXISTS games(game_id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS game_snapshots(
  ts INTEGER, game_id INTEGER, viewers INTEGER, channels INTEGER, big_channels INTEGER,
  PRIMARY KEY(game_id, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS streamer_days(
  day INTEGER, user_id INTEGER, game_id INTEGER, viewer_sum INTEGER, samples INTEGER,
  PRIMARY KEY(user_id, day, game_id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS big_streams(
  day INTEGER, game_id INTEGER, user_id INTEGER, name TEXT, peak INTEGER,
  PRIMARY KEY(game_id, day, user_id)) WITHOUT ROWID;
"""


def request_json(url, headers=None, data=None, tries=5):
    """Fetch JSON, waiting out rate limits and retrying brief server faults."""
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:
            if attempt == tries - 1 or (err.code != 429 and err.code < 500):
                raise
            wait = 2 ** attempt
            if err.code == 429:
                reset = int(err.headers.get("Ratelimit-Reset") or 0)
                wait = min(max(reset - time.time(), 1), 60)
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries - 1:
                raise
            wait = 2 ** attempt
        time.sleep(wait)


def get_token(client_id, secret):
    body = urllib.parse.urlencode({
        "client_id": client_id, "client_secret": secret,
        "grant_type": "client_credentials"}).encode()
    return request_json(TOKEN_URL, data=body)["access_token"]


def fetch_streams(client_id, token):
    """Return (streams, pages, complete), walking from most to fewest viewers."""
    headers = {"Client-Id": client_id, "Authorization": f"Bearer {token}"}
    streams, cursor = {}, None
    for page in range(1, MAX_PAGES + 1):
        params = {"first": 100, "type": "live"}
        if cursor:
            params["after"] = cursor
        body = request_json(f"{STREAMS_URL}?{urllib.parse.urlencode(params)}", headers)
        rows = body["data"]
        for row in rows:
            # Paging a live list can repeat a stream, so key by streamer.
            if row["viewer_count"] >= MIN_VIEWERS and row["game_id"]:
                streams[row["user_id"]] = row
        cursor = body.get("pagination", {}).get("cursor")
        # Check the whole page: a stray small stream can appear high in the list.
        if rows and max(row["viewer_count"] for row in rows) < MIN_VIEWERS:
            return list(streams.values()), page, True
        if not cursor:
            return list(streams.values()), page, False
    return list(streams.values()), MAX_PAGES, False


def fetch_complete(client_id, token, tries=3):
    """Twitch sometimes ends its list early. Such a list would distort every score."""
    for attempt in range(1, tries + 1):
        streams, pages, complete = fetch_streams(client_id, token)
        if complete:
            return streams, pages
        print(f"Try {attempt}: Twitch's list ended early, after {pages} pages.")
        if attempt < tries:
            time.sleep(15)
    sys.exit(f"No complete list after {tries} tries, so nothing was saved.")


def save_snapshot(db, streams, pages, complete, now):
    ts, day = int(now.timestamp()), int(now.strftime("%Y%m%d"))
    games = defaultdict(lambda: [0, 0, 0])
    names = {}
    for s in streams:
        total = games[int(s["game_id"])]
        total[0] += s["viewer_count"]
        total[1] += 1
        total[2] += s["viewer_count"] >= BIG_STREAMER
        names[int(s["game_id"])] = s["game_name"]
    with db:
        db.execute("INSERT INTO snapshots VALUES(?,?,?,?)",
                   (ts, len(streams), pages, int(complete)))
        db.executemany("INSERT INTO games VALUES(?,?) ON CONFLICT(game_id) "
                       "DO UPDATE SET name=excluded.name", names.items())
        db.executemany("INSERT INTO game_snapshots VALUES(?,?,?,?,?)",
                       [(ts, g, *t) for g, t in games.items() if t[0] >= MIN_GAME_VIEWERS])
        db.executemany(
            "INSERT INTO streamer_days VALUES(?,?,?,?,1) ON CONFLICT DO UPDATE SET "
            "viewer_sum=viewer_sum+excluded.viewer_sum, samples=samples+1",
            [(day, int(s["user_id"]), int(s["game_id"]), s["viewer_count"]) for s in streams])
        db.executemany(
            "INSERT INTO big_streams VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET "
            "peak=max(peak,excluded.peak), name=excluded.name",
            [(day, int(s["game_id"]), int(s["user_id"]), s["user_name"], s["viewer_count"])
             for s in streams if s["viewer_count"] >= BIG_STREAMER])
        # Drop snapshots that hold far fewer streams than usual: their list was cut short.
        db.execute("DELETE FROM snapshots WHERE streams < "
                   "(SELECT avg(streams) FROM snapshots) / 4")
        db.execute("DELETE FROM game_snapshots WHERE ts NOT IN (SELECT ts FROM snapshots)")
        cutoff = now - timedelta(days=KEEP_DAYS)
        old_day = int(cutoff.strftime("%Y%m%d"))
        for table in ("snapshots", "game_snapshots"):
            db.execute(f"DELETE FROM {table} WHERE ts < ?", (int(cutoff.timestamp()),))
        for table in ("streamer_days", "big_streams"):
            db.execute(f"DELETE FROM {table} WHERE day < ?", (old_day,))


def main(path):
    client_id = os.environ.get("TWITCH_CLIENT_ID")
    secret = os.environ.get("TWITCH_CLIENT_SECRET")
    if not client_id or not secret:
        sys.exit("Set TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET first (see README.md).")
    streams, pages = fetch_complete(client_id, get_token(client_id, secret))
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    save_snapshot(db, streams, pages, True, datetime.now(timezone.utc))
    db.close()
    lowest = min(s["viewer_count"] for s in streams)
    print(f"Saved {len(streams)} streams from {pages} pages; lowest viewer count {lowest}.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "state.sqlite")
