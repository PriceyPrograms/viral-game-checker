"""Send a Discord message for each game that newly passes all four tests.

Usage: DISCORD_WEBHOOK_URL=... python3 alert.py state.sqlite scores.json
"""
import json
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

QUIET_DAYS = 7  # do not announce the same game again within this time


def due(db, report):
    db.execute("CREATE TABLE IF NOT EXISTS alerts(game_id INTEGER PRIMARY KEY, ts INTEGER)")
    recent = {row[0] for row in db.execute(
        "SELECT game_id FROM alerts WHERE ts>=?", (int(time.time()) - QUIET_DAYS * 86400,))}
    return [g for g in report["games"] if g["viral"] and g["game_id"] not in recent]


def message(game):
    link = "https://www.twitch.tv/search?" + urllib.parse.urlencode({"term": game["name"]})
    return {
        "allowed_mentions": {"parse": []},
        "embeds": [{
            "title": f"{game['name']} is taking off"[:256], "url": link,
            "description": (
                f"**{game['viewers']:,}** viewers now\n"
                f"**{game['growth']:.1f}x** its share of viewers over the week before\n"
                f"**{game['big_streamers']}** streamers with 1,000+ viewers\n"
                f"Small streamers get **{game['small_streamer_lift']:.2f}x** their usual viewers")}]}


def send(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "User-Agent": "viral-game-checker"})
    urllib.request.urlopen(req, timeout=30).close()


def main(state, scores):
    url = os.environ.get("DISCORD_WEBHOOK_URL")
    if not url:
        print("DISCORD_WEBHOOK_URL is not set, so no alerts were sent.")
        return
    if os.environ.get("TEST_ALERT") == "true":
        send(url, {"content": "Test from Viral Game Checker: alerts are working."})
        print("Sent the test message.")
    with open(scores) as f:
        report = json.load(f)
    db = sqlite3.connect(state)
    games = due(db, report)
    for game in games:
        send(url, message(game))
        with db:
            db.execute("INSERT OR REPLACE INTO alerts VALUES(?,?)",
                       (game["game_id"], int(time.time())))
        time.sleep(1)
    print(f"Sent {len(games)} alerts.")


if __name__ == "__main__":
    main(*sys.argv[1:3])
