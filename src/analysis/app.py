"""Data Processing, Local Storage & Analysis/Forecasting GUI Service (Port 8003).

Subscribes to MQTT sensor topics independently, persists cleaned telemetry to local SQLite,
and provides interactive dashboards for:
1. Historical time-series visualization, moving-average smoothing & diurnal cycle
2. Multi-parameter Pearson/Spearman correlation heatmap & linear regression
3. Time-series simulation fitting & multi-step future forecasting (Ridge / HistGBR / Ensemble)
4. Regional multi-station spatial comparison
"""

import json
import logging
import math
from datetime import datetime
import threading
import time
from typing import Dict, List, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
import paho.mqtt.client as mqtt
from pydantic import BaseModel

from src.analysis.analytics import (
    compute_correlation_analysis,
    compute_history_overview,
    run_forecast_and_fit,
)
from src.analysis.db import SensorDatabase
from src.common.config import DEFAULT_MQTT_PORT, STATIONS, TOPIC_PREFIX, get_static_dir
from src.common.data_loader import IoTDataset
from src.common.net_utils import get_lan_ips


class AnalysisConnectReq(BaseModel):
    broker_host: str = "127.0.0.1"
    broker_port: int = DEFAULT_MQTT_PORT
    client_id: str = "iot_data_analyzer_01"
    topic: str = f"{TOPIC_PREFIX}/+/telemetry"
    qos: int = 1


class ForecastReq(BaseModel):
    station_id: str = "ST01"
    metric: str = "temperature"
    model_type: str = "ensemble"  # 'ridge' | 'gbr' | 'ensemble'
    test_ratio: float = 0.2
    horizon_hours: int = 72


class SeedReq(BaseModel):
    stations: List[str] = ["ST01", "ST02", "ST03", "ST04", "ST05"]
    max_records: int = 8222


class AnalysisEngine:
    def __init__(self):
        self.db = SensorDatabase()
        self.client: Optional[mqtt.Client] = None
        self.connected = False
        self.broker_host = "127.0.0.1"
        self.broker_port = DEFAULT_MQTT_PORT
        self.client_id = "iot_data_analyzer_01"
        self.subscribed_topic = f"{TOPIC_PREFIX}/+/telemetry"

        self.ingested_live_count = 0
        self._buffer: List[Dict] = []
        self._buf_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self.skipped = 0
        self.write_error = ""
        self._stop_flush = threading.Event()
        self._flush_thread = threading.Thread(target=self._flush_loop, daemon=True)
        self._flush_thread.start()

    def ingest(self, data: Dict) -> None:
        # Demo messages remain visible on the live monitor only.
        try:
            if data.get("source") == "manual" or data.get("is_anomaly"):
                raise ValueError("demo")
            datetime.strptime(data["timestamp"], "%Y-%m-%dT%H:%M:%S")
            if not isinstance(data.get("station_id"), str) or not data["station_id"]:
                raise ValueError("station")
            for key in ("temperature", "humidity", "pressure", "lng", "lat"):
                if key in ("lng", "lat") and key not in data:
                    continue
                data[key] = float(data[key])
                if not math.isfinite(data[key]):
                    raise ValueError(key)
            for key in ("station_name", "zone"):
                if key in data and not isinstance(data[key], str):
                    raise ValueError(key)
        except (ValueError, KeyError, TypeError, OverflowError):
            with self._buf_lock:
                self.skipped += 1
            return
        with self._buf_lock:
            self._buffer.append(data)
            self.ingested_live_count += 1

    def flush(self) -> bool:
        with self._write_lock:
            with self._buf_lock:
                batch = self._buffer[:]
            if not batch:
                return True
            try:
                self.db.bulk_upsert(batch)
            except Exception as exc:
                if self.write_error != str(exc):
                    logging.exception("SQLite write failed, retaining pending readings")
                self.write_error = str(exc)
                return False
            with self._buf_lock:
                del self._buffer[:len(batch)]
                self.write_error = ""
            return True

    def _flush_loop(self) -> None:
        while not self._stop_flush.wait(0.4):
            self.flush()

    def clear(self) -> None:
        with self._write_lock, self._buf_lock:
            self.db.clear_all()
            self._buffer.clear()
            self.ingested_live_count = self.skipped = 0
            self.write_error = ""

    def shutdown(self) -> None:
        self.disconnect()
        self._stop_flush.set()
        self._flush_thread.join()
        for _ in range(3):
            if self.flush():
                return
            time.sleep(0.4)
        # Preserve uncommitted rows for recovery even on persistent SQLite failure.
        path = self.db.db_path.with_name(f"pending-{time.time_ns()}.json")
        path.write_text(json.dumps(self._buffer, ensure_ascii=False), encoding="utf-8")
        logging.error("Uncommitted readings saved to %s", path)

    def connect(self, req: AnalysisConnectReq) -> Dict:
        self.disconnect()
        self.broker_host = req.broker_host.strip() or "127.0.0.1"
        self.broker_port = int(req.broker_port)
        self.client_id = req.client_id.strip() or "iot_data_analyzer_01"
        self.subscribed_topic = req.topic.strip() or f"{TOPIC_PREFIX}/+/telemetry"

        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            protocol=mqtt.MQTTv311,
            clean_session=True,
        )

        connect_evt = threading.Event()
        err_msg: List[str] = []

        def on_connect(c, userdata, flags, reason_code, properties):
            if reason_code == 0:
                self.connected = True
                c.subscribe(self.subscribed_topic, qos=max(0, min(2, req.qos)))
            else:
                err_msg.append(f"Broker 拒绝连接: reason_code={reason_code}")
            connect_evt.set()

        def on_disconnect(c, userdata, disconnect_flags, reason_code, properties):
            self.connected = False

        def on_message(c, userdata, msg):
            try:
                data = json.loads(msg.payload.decode("utf-8", errors="replace"))
            except Exception:
                return
            if not isinstance(data, dict):
                return
            self.ingest(data)

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message

        try:
            client.connect(self.broker_host, self.broker_port, keepalive=60)
            client.loop_start()
        except Exception as exc:
            return {"ok": False, "message": f"无法连接 {self.broker_host}:{self.broker_port} ({exc})"}

        connect_evt.wait(timeout=4.0)
        if not self.connected:
            client.loop_stop()
            return {"ok": False, "message": err_msg[0] if err_msg else "连接超时"}

        self.client = client
        return {"ok": True, "message": f"数据处理端已连接并订阅 '{self.subscribed_topic}'，自动写入本地 SQLite"}

    def disconnect(self) -> Dict:
        if self.client is not None:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass
            self.client = None
        self.connected = False
        return {"ok": True, "message": "已断开 MQTT 订阅"}

    def seed_from_dataset(self, req: SeedReq) -> Dict:
        """Fast helper to populate SQLite with historical dataset for immediate full-scale analysis/forecasting."""
        ds = IoTDataset(clean_mode="interpolate")
        rows_to_insert = []
        limit = max(100, min(len(ds.records), int(req.max_records)))
        for row in ds.records[:limit]:
            for sid in req.stations:
                rows_to_insert.append(ds.get_station_reading(row, sid))
        count = self.db.bulk_upsert(rows_to_insert)
        return {
            "ok": True,
            "inserted": count,
            "processed": len(rows_to_insert),
            "message": f"处理 {len(rows_to_insert)} 条，新增 {count} 条，更新 {len(rows_to_insert) - count} 条",
        }

    def status(self) -> Dict:
        return {
            "connected": self.connected,
            "broker_host": self.broker_host,
            "broker_port": self.broker_port,
            "client_id": self.client_id,
            "subscribed_topic": self.subscribed_topic,
            "ingested_live_count": self.ingested_live_count,
            "pending": len(self._buffer),
            "skipped": self.skipped,
            "write_error": self.write_error,
            "db_summary": self.db.get_summary(),
            "stations": STATIONS,
            "lan_ips": get_lan_ips(),
        }


engine = AnalysisEngine()


def create_app() -> FastAPI:
    app = FastAPI(title="物联网数据处理、存储与分析预测端")
    static_dir = get_static_dir()
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.on_event("shutdown")
    def _on_shutdown():
        engine.shutdown()

    @app.get("/")
    def index():
        return FileResponse(str(static_dir / "analysis.html"))

    @app.get("/api/status")
    def api_status():
        return JSONResponse(engine.status())

    @app.post("/api/connect")
    def api_connect(req: AnalysisConnectReq):
        return JSONResponse(engine.connect(req))

    @app.post("/api/disconnect")
    def api_disconnect():
        return JSONResponse(engine.disconnect())

    @app.post("/api/db/seed")
    def api_seed(req: SeedReq):
        try:
            return JSONResponse(engine.seed_from_dataset(req))
        except Exception as exc:
            return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)

    @app.post("/api/db/clear")
    def api_clear_db():
        engine.clear()
        return JSONResponse({"ok": True, "message": "已清空本地数据库"})

    @app.get("/api/db/export.csv")
    def api_export_csv(station_id: Optional[str] = None):
        csv_text = engine.db.export_csv(station_id=station_id)
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=iot_sensor_data.csv"},
        )

    @app.get("/api/history")
    def api_history(
        station_id: str = "ST01",
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        ma_window: int = 12,
    ):
        rows = engine.db.query_series(station_id=station_id, start_time=start_time, end_time=end_time)
        return JSONResponse(compute_history_overview(rows, ma_window=ma_window))

    @app.get("/api/correlation")
    def api_correlation(
        station_id: str = "ST01",
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
    ):
        rows = engine.db.query_series(station_id=station_id, start_time=start_time, end_time=end_time)
        return JSONResponse(compute_correlation_analysis(rows))

    @app.post("/api/forecast")
    def api_forecast(req: ForecastReq):
        rows = engine.db.query_series(station_id=req.station_id)
        res = run_forecast_and_fit(
            rows=rows,
            metric=req.metric,
            model_type=req.model_type,
            test_ratio=req.test_ratio,
            horizon_hours=req.horizon_hours,
        )
        return JSONResponse(res)

    return app


app = create_app()
