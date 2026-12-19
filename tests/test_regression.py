"""Fast, isolated checks. Run with python -m unittest discover -s tests."""
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("OMP_NUM_THREADS", "1")

from src.common.data_loader import IoTDataset
from src.analysis.analytics import run_forecast_and_fit
from src.subscriber.app import SubscriberEngine


class RegressionTests(unittest.TestCase):
    def test_future_observations_cannot_change_holdout_predictions(self):
        rows = IoTDataset().records
        changed = [dict(row, temperature=row["temperature"] + 10)
                   if row["timestamp"] >= "2014-06-06" else row for row in rows]
        a, b = (run_forecast_and_fit(sample)["backtest"] for sample in (rows, changed))
        self.assertEqual(a["predicted"], b["predicted"])
        self.assertNotEqual(a["rmse"], b["rmse"])
        self.assertEqual(a["timestamps"][0], "2014-06-06 00:00")

    def test_duplicate_split_and_offline_timeout(self):
        engine = SubscriberEngine()
        engine.connected = True
        with patch("src.subscriber.app.time.monotonic", return_value=100):
            for _ in range(2):
                engine._ingest_message("iot/region/ST01/temperature",
                                       '{"2014-02-13T00:00:00":"30"}', 1, False)
            snap = engine.snapshot()
            self.assertEqual(len(snap["alerts"]), 1)
            self.assertEqual(len(snap["history"]), 1)
            self.assertTrue(snap["stations"][0]["alert_active"])
        with patch("src.subscriber.app.time.monotonic", return_value=107):
            st = engine.snapshot()["stations"][0]
            self.assertTrue(st["online"])
            self.assertFalse(st["alert_active"])
        with patch("src.subscriber.app.time.monotonic", return_value=111):
            self.assertFalse(engine.snapshot()["stations"][0]["online"])

    def test_retry_clear_and_shutdown(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, IOT_STORAGE_DIR=temp):
            from src.analysis.app import AnalysisEngine, engine
            engine.shutdown()
            test = AnalysisEngine()
            test._stop_flush.set()
            test._flush_thread.join()
            ds = IoTDataset()
            row = ds.get_station_reading(ds.records[0], "ST01")
            test.ingest(row)
            with patch.object(test.db, "bulk_upsert", side_effect=OSError("busy")), self.assertLogs():
                self.assertFalse(test.flush())
            self.assertEqual(test.status()["pending"], 1)
            self.assertTrue(test.flush())
            self.assertEqual(test.db.get_summary()["total_rows"], 1)
            test.ingest(row)
            test.clear()
            self.assertTrue(test.flush())
            self.assertEqual(test.db.get_summary()["total_rows"], 0)
            test.ingest(row)
            test.shutdown()
            self.assertEqual(test.db.get_summary()["total_rows"], 1)
