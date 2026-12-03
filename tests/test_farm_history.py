"""Farm totals use an isolated database; no mining hardware is required."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request


class FarmHistoryTests(unittest.TestCase):
    NOW = 1_800_000_000  # Aligned to a minute.

    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.TemporaryDirectory()
        source = Path(__file__).resolve().parents[1] / "server" / "server.py"
        spec = importlib.util.spec_from_file_location("minerhub_test_server", source)
        cls.server = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"MINERHUB_DATA": cls.data.name}):
            spec.loader.exec_module(cls.server)
        cls.server.init_db(quiet=True)

    @classmethod
    def tearDownClass(cls):
        cls.server.DB.close()
        cls.data.cleanup()

    def setUp(self):
        self.server.x("DELETE FROM history")
        self.clock = patch.object(self.server.time, "time", return_value=self.NOW)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def sample(self, rig, ago=0, hs=10, power=100, algo="pearlhash"):
        self.server.x("INSERT INTO history(rig_id,ts,hs,power,algo) VALUES(?,?,?,?,?)",
                      (rig, self.NOW - ago, hs, power, algo))

    def history(self, hours=6):
        data = self.server.api_farm_history(hours)
        self.assertTrue(data["ok"])
        return {p["ts"]: p for p in data["history"]}

    def test_asynchronous_samples_sum_rigs_once(self):
        for ago in (175, 115, 55):
            self.sample("a", ago)
        for ago in (140, 80, 20):
            self.sample("b", ago, hs=20, power=200)
        hist = self.history()
        for ago in (120, 60, 0):
            self.assertEqual(hist[self.NOW - ago]["hs"], {"pearlhash": 30})
            self.assertEqual(hist[self.NOW - ago]["power"], 300)

    def test_newest_reading_replaces_previous_reading(self):
        self.sample("a", 50, hs=10)
        self.sample("a", 20, hs=15)
        self.sample("a", 20, hs=25)
        self.assertEqual(self.history()[self.NOW]["hs"], {"pearlhash": 25})

    def test_offline_rig_expires_while_other_rig_reports(self):
        self.sample("a", 300)
        for ago in range(300, -1, -60):
            self.sample("b", ago, hs=20, power=200)
        hist = self.history()
        self.assertEqual(hist[self.NOW - 240]["power"], 300)
        self.assertEqual(hist[self.NOW - 180]["power"], 200)
        self.assertEqual(hist[self.NOW]["hs"], {"pearlhash": 20})

    def test_monitoring_gap_is_null_and_reported_zero_is_zero(self):
        self.sample("a", 300)
        self.sample("a", 60, hs=0, power=30, algo="")
        hist = self.history()
        self.assertIsNone(hist[self.NOW - 180]["hs"])
        self.assertIsNone(hist[self.NOW - 180]["power"])
        self.assertEqual(hist[self.NOW]["hs"], {"pearlhash": 0})
        self.assertEqual(hist[self.NOW]["power"], 30)

    def test_algorithms_remain_separate_and_power_is_combined(self):
        self.sample("a", algo="pearlhash", hs=100)
        self.sample("b", algo="quantus", hs=2, power=200)
        point = self.history()[self.NOW]
        self.assertEqual(point["hs"], {"pearlhash": 100, "quantus": 2})
        self.assertEqual(point["power"], 300)

    def test_long_range_averages_totals_and_keeps_gaps(self):
        for ago in range(1200, -1, -60):
            self.sample("a", ago)
            self.sample("b", ago, hs=20, power=200)
        result = self.server.api_farm_history(168)
        self.assertLessEqual(len(result["history"]), 720)
        self.assertEqual(result["history"][-1]["hs"], {"pearlhash": 30})
        self.assertEqual(result["history"][-1]["power"], 300)
        self.assertIsNone(result["history"][0]["power"])

    def test_empty_database_and_invalid_ranges(self):
        self.assertEqual(self.server.api_farm_history()["history"], [])
        for hours in ("nan", "inf", "-1", "999999", "abc", "", 0):
            self.assertFalse(self.server.api_farm_history(hours)["ok"])

    def test_api_requires_session_and_preserves_security_entrance(self):
        self.server.sset("entrance", "test-entry")
        httpd = self.server.ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % httpd.server_port
        try:
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base + "/api/farm/history")
            self.assertEqual(error.exception.code, 404)
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base + "/test-entry/api/farm/history")
            self.assertEqual(error.exception.code, 401)
            self.sample("a")
            req = urllib.request.Request(base + "/test-entry/api/farm/history?hours=6",
                                         headers={"Cookie": "mh_session=" + self.server.make_session()})
            with urllib.request.urlopen(req) as response:
                data = json.load(response)
            self.assertTrue(data["ok"])
            self.assertEqual(data["history"][-1]["power"], 100)
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join()
            self.server.sset("entrance", "")


if __name__ == "__main__":
    unittest.main()
