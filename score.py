"""Rank games from the collected history on four tests, and write the result as JSON.

Usage: python3 score.py state.sqlite scores.json
A test is null until there is enough history to judge it.
"""
import json
import sqlite3
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

MIN_VIEWERS = 2000        # good current audience
MIN_GROWTH = 1.5          # climbing: 50% above the week before
MIN_BIG_STREAMERS = 3     # streamers with 1,000+ viewers, today or yesterday
MIN_SMALL_LIFT = 1.25     # small streamers: 25% above their own usual
SMALL_RANGE = (5, 100)    # usual average viewers of a small streamer
MIN_SMALL_STREAMERS = 10  # how many must be measurable before judging a game
MIN_USUAL_SAMPLES = 3
MIN_GAME_SAMPLES = 2
BASELINE_DAYS = 7
MIN_BASELINE_SPAN = 6     # days the baseline must cover
MIN_BASELINE_SNAPSHOTS = 12
FLOOR_VIEWERS = 200       # smaller games are not in the history

# Categories on Twitch that are not video games. This is a list, not a lookup,
# because a brand-new game can be missing from game databases.
NOT_GAMES = {name.casefold() for name in (
    "Just Chatting", "IRL", "Special Events", "Always On", "Games + Demos", "ASMR",
    "Art", "DJs", "Music", "Retro", "Sports", "Talk Shows & Podcasts", "Slots",
    "Virtual Casino", "Casino Jackpot", "Poker", "Crypto", "I'm Only Sleeping",
    "Animals, Aquariums, and Zoos", "Pools, Hot Tubs, and Beaches",
    "Software and Game Development", "Co-working & Studying", "Fitness & Health",
    "Food & Drink", "Travel & Outdoors", "Politics", "Science & Technology",
    "Makers & Crafting", "Beauty & Body Art", "Miniatures & Models",
    "Writing & Reading", "Watch Parties", "Tabletop RPGs", "Board Games")}


def day_number(when):
    return int(when.strftime("%Y%m%d"))


def growth_by_game(db, now_ts):
    """Compare each game's share of viewers in the last day with the week before.

    Shares are used because Twitch's total audience rises and falls through the day.
    """
    recent_from = now_ts - 86400
    base_from = recent_from - BASELINE_DAYS * 86400
    totals = dict(db.execute(
        "SELECT ts, sum(viewers) FROM game_snapshots WHERE ts>=? GROUP BY ts", (base_from,)))
    recent = [ts for ts in totals if ts >= recent_from]
    base = [ts for ts in totals if ts < recent_from]
    ready = (len(base) >= MIN_BASELINE_SNAPSHOTS
             and recent_from - min(base) >= MIN_BASELINE_SPAN * 86400)
    if not ready:
        return {}, False
    shares = defaultdict(lambda: [0.0, 0.0])
    for ts, game, viewers in db.execute(
            "SELECT ts, game_id, viewers FROM game_snapshots WHERE ts>=?", (base_from,)):
        shares[game][ts < recent_from] += viewers / totals[ts]
    floor = FLOOR_VIEWERS / statistics.mean(totals[ts] for ts in recent)
    # A game missing from a snapshot counts as zero there.
    return {game: (new / len(recent)) / max(old / len(base), floor)
            for game, (new, old) in shares.items()}, True


def small_streamer_lift(db, now):
    """For each game: (median lift, streamers measured) against their other games."""
    since = day_number(now - timedelta(days=28))
    recent = day_number(now - timedelta(days=7))
    rows = db.execute(
        "SELECT user_id, game_id, sum(viewer_sum), sum(samples), "
        "sum(CASE WHEN day>=? THEN viewer_sum ELSE 0 END), "
        "sum(CASE WHEN day>=? THEN samples ELSE 0 END) "
        "FROM streamer_days WHERE day>=? GROUP BY user_id, game_id ORDER BY user_id",
        (recent, recent, since))
    lifts = defaultdict(list)

    def finish(games):
        if len(games) < 2:
            return
        total, count = sum(g[1] for g in games), sum(g[2] for g in games)
        for game, all_sum, all_n, new_sum, new_n in games:
            usual_n = count - all_n
            if new_n < MIN_GAME_SAMPLES or usual_n < MIN_USUAL_SAMPLES:
                continue
            usual = (total - all_sum) / usual_n
            if SMALL_RANGE[0] <= usual <= SMALL_RANGE[1]:
                lifts[game].append(new_sum / new_n / usual)

    user, games = None, []
    for row in rows:
        if row[0] != user:
            finish(games)
            user, games = row[0], []
        games.append(row[1:])
    finish(games)
    return {game: (statistics.median(values), len(values)) for game, values in lifts.items()}


def trends(db, games, since):
    """Viewer history for the dashboard: {game_id: [[ts, viewers], ...]}, zero when absent."""
    times = [r[0] for r in db.execute("SELECT ts FROM snapshots WHERE ts>=? ORDER BY ts", (since,))]
    out = {}
    for game in games:
        seen = dict(db.execute(
            "SELECT ts, viewers FROM game_snapshots WHERE game_id=? AND ts>=?", (game, since)))
        out[game] = [[ts, seen.get(ts, 0)] for ts in times]
    return out


def score(db):
    now_ts = db.execute("SELECT max(ts) FROM snapshots").fetchone()[0]
    if now_ts is None:
        raise SystemExit("There are no snapshots to score yet.")
    now = datetime.fromtimestamp(now_ts, timezone.utc)
    growth, growth_ready = growth_by_game(db, now_ts)
    lifts = small_streamer_lift(db, now)
    big = dict(db.execute(
        "SELECT game_id, count(DISTINCT user_id) FROM big_streams WHERE day>=? GROUP BY game_id",
        (day_number(now - timedelta(days=1)),)))
    results = []
    for game, name, viewers, channels in db.execute(
            "SELECT game_id, name, viewers, channels FROM game_snapshots "
            "JOIN games USING(game_id) WHERE ts=?", (now_ts,)):
        if name.casefold() in NOT_GAMES:
            continue
        lift, measured = lifts.get(game, (None, 0))
        if measured < MIN_SMALL_STREAMERS:
            lift = None
        rise = growth.get(game)
        tests = {
            "audience": viewers >= MIN_VIEWERS,
            "climbing": None if rise is None else rise >= MIN_GROWTH,
            "big_streamers": big.get(game, 0) >= MIN_BIG_STREAMERS,
            "small_streamers": None if lift is None else lift >= MIN_SMALL_LIFT,
        }
        results.append({
            "game_id": game, "name": name, "viewers": viewers, "channels": channels,
            "growth": None if rise is None else round(rise, 2),
            "big_streamers": big.get(game, 0),
            "small_streamer_lift": None if lift is None else round(lift, 2),
            "small_streamers_measured": measured,
            "tests": tests, "passed": sum(t is True for t in tests.values()),
            "viral": all(t is True for t in tests.values()),
        })
    results.sort(key=lambda r: (r["passed"], r["growth"] or 0, r["viewers"]), reverse=True)
    shown = [r["game_id"] for r in results if r["tests"]["audience"] or r["passed"] >= 2]
    history = trends(db, shown, now_ts - 8 * 86400)
    for r in results:
        r["trend"] = history.get(r["game_id"], [])
    return {"updated": now.isoformat(), "growth_ready": growth_ready, "games": results}


def summary(report, limit=20):
    def show(value, form):
        return "not yet" if value is None else form.format(value)
    lines = [f"Updated {report['updated']}", "",
             "| Game | Tests passed | Viewers | Growth | Big streamers | Small-streamer lift |",
             "|---|---|---|---|---|---|"]
    for g in report["games"][:limit]:
        name = g["name"].replace("|", "\\|")
        lines.append(f"| {name} | {g['passed']} of 4 | {g['viewers']:,} | "
                     f"{show(g['growth'], '{:.2f}x')} | {g['big_streamers']} | "
                     f"{show(g['small_streamer_lift'], '{:.2f}x')} |")
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    report = score(sqlite3.connect(sys.argv[1]))
    with open(sys.argv[2], "w") as out:
        json.dump(report, out)
    print(summary(report))
