import os
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube

NOW = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)


def report(count=1):
    return {"games": [{"game_id": i, "name": f"Game {i}", "tests": {"audience": True}}
                      for i in range(count)]}


def video(title, views, tags=()):
    return {"snippet": {"title": title, "tags": list(tags)}, "statistics": {"viewCount": str(views)}}


class YouTubeTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_counts_only_videos_naming_the_game(self):
        replies = [{"items": [{"id": {"videoId": c}} for c in "abcd"]},
                   {"items": [video("I tried ROB RUN!", 100), video("best clips", 50, ["rob run"]),
                              video("Rob Runner 5", 900), video("Chess", 900)]}]
        with mock.patch.object(youtube, "request_json", side_effect=replies) as req:
            self.assertEqual(youtube.check_game("KEY", "ROB RUN", NOW), (2, 150))
        self.assertNotIn("KEY", req.call_args_list[0].args[0])

    def test_stays_inside_the_daily_search_limit(self):
        with mock.patch.object(youtube, "check_game", return_value=(1, 10)) as check:
            for half_hours in range(48):
                youtube.update(self.db, report(60), "KEY", NOW + timedelta(minutes=30 * half_hours))
        self.assertLessEqual(check.call_count, 100)
        self.assertEqual(check.call_count, 80)

    def test_numbers_carry_over_between_checks(self):
        with mock.patch.object(youtube, "check_game", return_value=(3, 70)):
            youtube.update(self.db, report(), "KEY", NOW)
        later = report()
        youtube.update(self.db, later, None, NOW + timedelta(hours=1))
        self.assertEqual(later["games"][0]["youtube"]["views"], 70)

    def test_no_key_leaves_numbers_empty(self):
        r = report()
        youtube.update(self.db, r, None, NOW)
        self.assertIsNone(r["games"][0]["youtube"])


if __name__ == "__main__":
    unittest.main()
