import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import alert

GAME = {"game_id": 1, "name": "Hit", "viral": True, "viewers": 5000, "growth": 3.0,
        "big_streamers": 4, "small_streamer_lift": 1.5}


class AlertTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = os.path.join(folder.name, "s.sqlite")
        self.scores = os.path.join(folder.name, "scores.json")
        with open(self.scores, "w") as f:
            json.dump({"games": [GAME, {**GAME, "game_id": 2, "viral": False}]}, f)

    def run_once(self, url="https://hook", **kw):
        with mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": url}), \
                mock.patch.object(alert, "send", **kw) as send, mock.patch("time.sleep"):
            alert.main(self.state, self.scores)
        return send

    def test_announces_a_game_once(self):
        self.assertEqual(self.run_once().call_count, 1)
        self.assertEqual(self.run_once().call_count, 0)

    def test_failed_send_is_tried_again(self):
        with self.assertRaises(OSError):
            self.run_once(side_effect=OSError)
        self.assertEqual(self.run_once().call_count, 1)

    def test_no_webhook_sends_nothing(self):
        self.assertEqual(self.run_once(url="").call_count, 0)


if __name__ == "__main__":
    unittest.main()
