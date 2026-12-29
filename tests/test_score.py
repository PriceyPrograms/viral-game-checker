import os
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import collector
import score

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
HIT, STEADY, CHAT, OTHER = 1, 2, 3, 4
NAMES = {HIT: "Hit", STEADY: "Steady", CHAT: "Just Chatting", OTHER: "Other"}


def streams(user, viewers, game, count=1):
    return [{"user_id": str(user + i), "user_name": f"u{user + i}", "game_id": str(game),
             "game_name": NAMES[game], "viewer_count": viewers} for i in range(count)]


def build(days=8, scale=lambda i: 1):
    """Steady and Just Chatting run all week; Hit appears in the last day."""
    db = sqlite3.connect(":memory:")
    db.executescript(collector.SCHEMA)
    steps = days * 4
    for i in range(steps + 1):
        when = NOW - timedelta(hours=6 * (steps - i))
        s = scale(i)
        rows = streams(100, 2000 * s, STEADY, 5) + streams(200, 5000 * s, CHAT, 5)
        if when > NOW - timedelta(days=1):
            rows += streams(300, 1500 * s, HIT, 3) + streams(1000, 60, HIT, 12)
        else:
            rows += streams(1000, 30, OTHER, 12)
        collector.save_snapshot(db, rows, 1, True, when)
    return db


class ScoreTest(unittest.TestCase):
    def by_name(self, db):
        self.report = score.score(db)
        self.addCleanup(db.close)
        return {g["name"]: g for g in self.report["games"]}

    def test_new_hit_passes_everything_and_ranks_first(self):
        games = self.by_name(build())
        self.assertTrue(games["Hit"]["viral"])
        self.assertEqual(self.report["games"][0]["name"], "Hit")
        self.assertEqual(games["Hit"]["small_streamer_lift"], 2.0)
        self.assertEqual(games["Hit"]["big_streamers"], 3)

    def test_steady_game_is_not_climbing(self):
        self.assertIs(self.by_name(build())["Steady"]["tests"]["climbing"], False)

    def test_site_wide_rise_is_not_growth(self):
        games = self.by_name(build(scale=lambda i: 3 if i >= 29 else 1))
        self.assertLess(games["Steady"]["growth"], 1.5)

    def test_non_games_are_left_out(self):
        self.assertNotIn("Just Chatting", self.by_name(build()))

    def test_short_history_gives_no_verdict(self):
        games = self.by_name(build(days=3))
        self.assertFalse(self.report["growth_ready"])
        self.assertIsNone(games["Hit"]["tests"]["climbing"])
        self.assertFalse(games["Hit"]["viral"])


if __name__ == "__main__":
    unittest.main()
