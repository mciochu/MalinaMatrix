"""Regression tests for the SQLite history path (stdlib unittest only)."""
import concurrent.futures
import datetime as dt
import json
import os
import sqlite3
import stat
import tempfile
import unittest
from unittest import mock

import sys
from zegar_app import history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="malina-history-test-")
        self.old_db = history.DB_PATH
        self.old_web = history.WEB_DIR
        history.DB_PATH = os.path.join(self.temp.name, "history.db")
        history.WEB_DIR = os.path.join(self.temp.name, "www")
        os.mkdir(history.WEB_DIR)
        with history._cache_lock:
            history._history_version = 0
            history._hourly_cache = []
            history._hourly_cache_updated = 0.0
            history._hourly_cache_hours = None
            history._hourly_cache_version = -1
            history._hourly_cache_ready = False
            history._hourly_cache_refresh_pending = set()
            history._hourly_cache_retry_at = {}
        self.assertTrue(history.init_db())

    def tearDown(self):
        history.DB_PATH = self.old_db
        history.WEB_DIR = self.old_web
        self.temp.cleanup()

    def insert(self, timestamp, temperature, humidity, pressure):
        conn = sqlite3.connect(history.DB_PATH, timeout=5)
        try:
            conn.execute(
                "INSERT INTO readings(timestamp,temperature,humidity,pressure) VALUES(?,?,?,?)",
                (timestamp, temperature, humidity, pressure),
            )
            conn.commit()
        finally:
            conn.close()

    def test_index_and_empty_ranges(self):
        conn = sqlite3.connect(history.DB_PATH)
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(readings)")}
        conn.close()
        self.assertIn("idx_readings_timestamp", indexes)
        self.assertEqual(history.get_history_range("24h"), {
            "range": "24h", "count": 0, "latest": None, "data": []
        })
        self.assertIsNone(history.get_latest_reading())

    def test_supported_ranges_order_rounding_and_nulls(self):
        now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
        self.insert((now - dt.timedelta(hours=27)).strftime("%Y-%m-%d %H:%M:%S"), 10.04, 50.2, 1000.4)
        same_time = (now - dt.timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
        self.insert(same_time, 12.26, None, 1001.6)
        self.insert(same_time, None, 51.4, 1002.2)
        payload = history.get_history_range("24h")
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["data"][0]["temperature"], 12.3)
        self.assertIsNone(payload["data"][0]["humidity"])
        self.assertIsNone(payload["data"][1]["temperature"])
        self.assertEqual(payload["data"][1]["humidity"], 51)
        self.assertLessEqual(payload["data"][0]["timestamp"], payload["data"][1]["timestamp"])
        self.assertEqual(payload["latest"], payload["data"][-1])
        self.assertEqual(history.get_history_range("30d")["count"], 3)
        with self.assertRaises(ValueError):
            history.get_history_range("90d")

    def test_latest_reading(self):
        now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
        first = now.strftime("%Y-%m-%d %H:%M:%S")
        second = (now + dt.timedelta(seconds=5)).strftime("%Y-%m-%d %H:%M:%S")
        self.insert(first, 20.0, 40, 1000)
        self.insert(second, 21.0, 41, 1001)
        self.assertEqual(history.get_latest_reading()["temperature"], 21.0)

    def test_concurrent_writes_and_reads(self):
        base = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
        errors = []
        def writer(worker):
            for index in range(5):
                stamp = (base + dt.timedelta(seconds=worker * 10 + index)).strftime("%Y-%m-%d %H:%M:%S")
                if not history.log_to_db(20 + worker, 40 + index, 1000 + worker):
                    errors.append("write failed")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(writer, worker) for worker in range(4)]
            for _ in range(8):
                history.get_history_range("24h")
            for job in jobs:
                job.result()
        self.assertEqual(errors, [])
        self.assertEqual(history.get_history_range("24h")["count"], 20)

    def test_atomic_export_preserves_old_file_on_failure(self):
        path = os.path.join(history.WEB_DIR, "data.json")
        previous = b'[{"previous":true}]'
        with open(path, "wb") as stream:
            stream.write(previous)
        os.chmod(path, 0o640)
        with mock.patch.object(history.json, "dump", side_effect=OSError("simulated write failure")):
            self.assertFalse(history.export_json_for_web())
        with open(path, "rb") as stream:
            self.assertEqual(stream.read(), previous)
        self.assertFalse(any(name.endswith(".tmp") for name in os.listdir(history.WEB_DIR)))

        self.insert(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), 22.2, 45, 1003)
        self.assertTrue(history.export_json_for_web())
        with open(path, encoding="utf-8") as stream:
            payload = json.load(stream)
        self.assertEqual(list(payload[-1]), ["timestamp", "temperature", "humidity", "pressure"])
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o640)

    def test_led_aggregation_matches_legacy_algorithm(self):
        base = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
        for index in range(30):
            stamp = (base - dt.timedelta(minutes=(29 - index) * 5)).strftime("%Y-%m-%d %H:%M:%S")
            self.insert(stamp, 20 + index / 10, None if index % 7 == 0 else 40 + index % 4, 1000 + index % 3)

        conn = sqlite3.connect(history.DB_PATH)
        rows = conn.execute(
            "SELECT datetime(timestamp,'localtime'),temperature,humidity,pressure FROM readings ORDER BY timestamp,rowid"
        ).fetchall()
        conn.close()
        parsed = [(dt.datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S"), {
            "temperature": round(row[1], 1) if row[1] is not None else None,
            "humidity": round(row[2]) if row[2] is not None else None,
            "pressure": round(row[3]) if row[3] is not None else None,
        }) for row in rows]
        last_dt = max(item[0] for item in parsed)
        cutoff = last_dt - dt.timedelta(hours=6)
        bucket_secs = 6 * 3600 / 18
        buckets = [{"temps": [], "hums": [], "press": []} for _ in range(18)]
        for sample_dt, record in parsed:
            elapsed = (sample_dt - cutoff).total_seconds()
            if elapsed < 0:
                continue
            slot = min(17, int(elapsed / bucket_secs))
            weight = 1 + 2 * min(1.0, max(0.0, (elapsed - slot * bucket_secs) / bucket_secs))
            for key, field in (("temps", "temperature"), ("hums", "humidity"), ("press", "pressure")):
                value = record[field]
                if value is not None:
                    buckets[slot][key].append((float(value), weight))
        def mean(samples):
            return sum(v * w for v, w in samples) / sum(w for _, w in samples) if samples else None
        expected = []
        for slot, bucket in enumerate(buckets):
            temp, hum, press = mean(bucket["temps"]), mean(bucket["hums"]), mean(bucket["press"])
            expected.append({
                "slot": slot,
                "temp": round(temp, 1) if temp is not None else None,
                "hum": round(hum) if hum is not None else None,
                "press": round(press) if press is not None else None,
            })
        self.assertTrue(history.refresh_hourly_cache(6))
        self.assertEqual(history.get_hourly_averages(6), expected)


    def test_led_rounds_each_sample_before_weighting(self):
        latest = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
        first = latest - dt.timedelta(minutes=20)
        self.insert(first.strftime("%Y-%m-%d %H:%M:%S"), 20.09, 40.9, 1000.9)
        self.insert(latest.strftime("%Y-%m-%d %H:%M:%S"), 20.04, 40.4, 1000.4)
        self.assertTrue(history.refresh_hourly_cache(6))
        buckets = history.get_hourly_averages(6)
        # Last 20-minute bucket has weights 1 and 3; legacy JSON rounds samples first.
        self.assertEqual(buckets[-1]["temp"], 20.0)
        self.assertEqual(buckets[-1]["hum"], 40)
        self.assertEqual(buckets[-1]["press"], 1000)


    def test_display_getter_never_opens_sqlite(self):
        latest = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
        self.insert(latest.strftime("%Y-%m-%d %H:%M:%S"), 21.2, 42, 1001)
        self.assertTrue(history.refresh_hourly_cache(6))
        with mock.patch.object(history, "_connect", side_effect=AssertionError("display getter touched SQLite")):
            result = history.get_hourly_averages(6)
        self.assertEqual(len(result), 18)
        self.assertEqual(result[-1]["temp"], 21.2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
