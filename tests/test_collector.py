import io
import os
import sqlite3
import sys
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import collector


def stream(user, viewers, game="10"):
    return {"user_id": str(user), "user_name": f"u{user}", "game_id": game,
            "game_name": f"Game {game}", "viewer_count": viewers}


def page(rows, cursor=None):
    return {"data": rows, "pagination": {"cursor": cursor} if cursor else {}}


class FetchTest(unittest.TestCase):
    def fetch(self, *pages):
        with mock.patch.object(collector, "request_json", side_effect=pages) as req:
            return collector.fetch_streams("id", "token"), req

    def test_stops_at_minimum_and_removes_duplicates(self):
        (rows, pages, complete), req = self.fetch(
            page([stream(1, 2000), stream(2, 50)], "a"),
            page([stream(2, 48), stream(3, 4)], "b"), page([stream(4, 3)], "c"))
        self.assertEqual([r["user_id"] for r in rows], ["1", "2"])
        self.assertEqual((pages, complete), (3, True))
        self.assertIn("after=b", req.call_args.args[0])

    def test_stray_small_stream_does_not_end_the_list(self):
        (rows, _, complete), _ = self.fetch(
            page([stream(1, 154), stream(2, 0)], "a"), page([stream(3, 150)], "b"),
            page([stream(4, 4)], "c"))
        self.assertEqual([r["user_id"] for r in rows], ["1", "3"])
        self.assertTrue(complete)

    def test_short_or_empty_page_does_not_stop_early(self):
        (rows, _, complete), _ = self.fetch(
            page([stream(1, 90)], "a"), page([], "b"), page([stream(2, 60)]))
        self.assertEqual(len(rows), 2)
        self.assertFalse(complete)

    def test_incomplete_list_is_retried_and_never_saved(self):
        bad, good = ([stream(1, 900)], 1, False), ([stream(1, 900)], 9, True)
        with mock.patch("time.sleep"), mock.patch("builtins.print"):
            with mock.patch.object(collector, "fetch_streams", side_effect=[bad, good]):
                self.assertEqual(collector.fetch_complete("id", "t"), (good[0], 9))
            with mock.patch.object(collector, "fetch_streams", return_value=bad):
                with self.assertRaises(SystemExit):
                    collector.fetch_complete("id", "t")

    def test_waits_out_rate_limit(self):
        limited = urllib.error.HTTPError("u", 429, "slow", {"Ratelimit-Reset": "0"}, None)
        with mock.patch("urllib.request.urlopen",
                        side_effect=[limited, io.BytesIO(b'{"ok": 1}')]), \
                mock.patch("time.sleep") as sleep:
            self.assertEqual(collector.request_json("https://x"), {"ok": 1})
        sleep.assert_called_once_with(1)


class SaveTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(collector.SCHEMA)
        self.addCleanup(self.db.close)
        self.now = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)

    def save(self, rows, now=None):
        collector.save_snapshot(self.db, rows, 1, True, now or self.now)

    def test_totals_and_daily_averages(self):
        self.save([stream(1, 1500), stream(2, 50), stream(3, 20, "99")])
        self.save([stream(1, 1200), stream(2, 70)], self.now + timedelta(minutes=30))
        self.assertEqual(
            self.db.execute("SELECT viewers,channels,big_channels FROM game_snapshots "
                            "ORDER BY ts").fetchall(), [(1550, 2, 1), (1270, 2, 1)])
        self.assertEqual(
            self.db.execute("SELECT viewer_sum,samples FROM streamer_days "
                            "WHERE user_id=2").fetchone(), (120, 2))
        self.assertEqual(
            self.db.execute("SELECT name,peak FROM big_streams").fetchall(), [("u1", 1500)])

    def test_cut_short_snapshots_are_dropped(self):
        full = [stream(i, 100) for i in range(1, 41)]
        self.save(full, self.now - timedelta(hours=2))
        self.save(full[:2], self.now - timedelta(hours=1))
        self.save(full)
        for table in ("snapshots", "game_snapshots"):
            self.assertEqual(
                self.db.execute(f"SELECT count(*) FROM {table}").fetchone(), (2,), table)

    def test_old_history_is_removed(self):
        self.save([stream(1, 1500)], self.now - timedelta(days=40))
        self.save([stream(1, 1500)])
        for table in ("snapshots", "game_snapshots", "streamer_days", "big_streams"):
            self.assertEqual(
                self.db.execute(f"SELECT count(*) FROM {table}").fetchone(), (1,), table)


if __name__ == "__main__":
    unittest.main()
