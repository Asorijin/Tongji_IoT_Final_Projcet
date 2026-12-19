"""MQTT Publisher GUI Service (Port 8001).

Reads regional temperature/humidity/pressure NDJSON data files, performs chronological sorting
and missing-value cleaning, simulates 5 regional geo-located sensor stations, and publishes
MQTT 3.1.1 telemetry to any local or LAN MQTT Broker.
"""

from collections import deque
import json
import threading
import time
from typing import Deque, Dict, List, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import paho.mqtt.client as mqtt
from pydantic import BaseModel

from src.common.config import (
    DEFAULT_MQTT_PORT,
    STATIONS,
    STATIONS_MAP,
    TOPIC_PREFIX,
    get_static_dir,
)
from src.common.data_loader import IoTDataset
from src.common.net_utils import get_lan_ips


class ConnectReq(BaseModel):
    broker_host: str = "127.0.0.1"
    broker_port: int = DEFAULT_MQTT_PORT
    client_id: str = "iot_publisher_01"
    username: str = ""
    password: str = ""


class StartPublishReq(BaseModel):
    stations: List[str] = ["ST01", "ST02", "ST03", "ST04", "ST05"]
    qos: int = 1
    retain: bool = False
    interval_ms: int = 300
    batch_per_tick: int = 1
    start_index: int = 0
    end_index: Optional[int] = None
    publish_split_topics: bool = True
    loop: bool = False


class ManualPublishReq(BaseModel):
    station_id: str = "ST01"
    timestamp: str = ""
    temperature: float = 22.5
    humidity: float = 60.0
    pressure: float = 1012.0
    qos: int = 1
    retain: bool = False
    is_anomaly: bool = False


class CleanModeReq(BaseModel):
    clean_mode: str = "interpolate"


class PublisherEngine:
    def __init__(self):
        self.dataset = IoTDataset(clean_mode="interpolate")
        self.client: Optional[mqtt.Client] = None
        self.connected = False
        self.broker_host = "127.0.0.1"
        self.broker_port = DEFAULT_MQTT_PORT
        self.client_id = "iot_publisher_01"

        self.publishing = False
        self.paused = False
        self.current_index = 0
        self.end_index = len(self.dataset.records)
        self.sent_messages = 0
        self.sent_batches = 0
        self.publish_rate_mps = 0.0
        self.last_published: Optional[Dict] = None
        self.active_stations: List[str] = ["ST01", "ST02", "ST03", "ST04", "ST05"]
        self.qos = 1
        self.retain = False
        self.interval_ms = 300
        self.batch_per_tick = 1
        self.publish_split_topics = True
        self.loop = False

        self.logs: Deque[Dict] = deque(maxlen=250)
        self.rate_history: Deque[Dict] = deque(maxlen=60)
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def _log(self, level: str, text: str, topic: str = "", payload: str = "") -> None:
        self.logs.append({
            "time": time.strftime("%H:%M:%S"),
            "level": level,
            "text": text,
            "topic": topic,
            "payload": payload,
        })

    def connect(self, req: ConnectReq) -> Dict:
        self.disconnect()
        self.broker_host = req.broker_host.strip() or "127.0.0.1"
        self.broker_port = int(req.broker_port)
        self.client_id = req.client_id.strip() or "iot_publisher_01"

        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            protocol=mqtt.MQTTv311,
            clean_session=True,
        )
        if req.username:
            client.username_pw_set(req.username, req.password)

        connect_evt = threading.Event()
        err_msg: List[str] = []

        def on_connect(c, userdata, flags, reason_code, properties):
            if reason_code == 0:
                self.connected = True
                self._log("INFO", f"已连接 MQTT Broker {self.broker_host}:{self.broker_port} (ClientID={self.client_id})")
                # Publish retained station location metadata
                for st in STATIONS:
                    meta_topic = f"{TOPIC_PREFIX}/{st['station_id']}/meta"
                    c.publish(meta_topic, json.dumps(st, ensure_ascii=False), qos=1, retain=True)
            else:
                err_msg.append(f"Broker 拒绝连接: reason_code={reason_code}")
            connect_evt.set()

        def on_disconnect(c, userdata, disconnect_flags, reason_code, properties):
            self.connected = False
            self._log("WARN", f"已断开与 Broker 的连接 (code={reason_code})")

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect

        try:
            client.connect(self.broker_host, self.broker_port, keepalive=60)
            client.loop_start()
        except Exception as exc:
            self._log("ERROR", f"连接失败: {exc}")
            return {"ok": False, "message": f"无法连接到 {self.broker_host}:{self.broker_port} ({exc})"}

        connect_evt.wait(timeout=4.0)
        if not self.connected:
            client.loop_stop()
            msg = err_msg[0] if err_msg else "连接超时，请确认 MQTT Broker 已启动且 IP/端口正确"
            self._log("ERROR", msg)
            return {"ok": False, "message": msg}

        self.client = client
        return {"ok": True, "message": f"成功连接至 {self.broker_host}:{self.broker_port}"}

    def disconnect(self) -> Dict:
        self.stop_publishing()
        if self.client is not None:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass
            self.client = None
        self.connected = False
        return {"ok": True, "message": "已断开连接"}

    def _publish_reading(self, reading: Dict, qos: int, retain: bool, split_topics: bool) -> int:
        if not self.client or not self.connected:
            return 0
        sid = reading["station_id"]
        count = 0

        # 1. Combined telemetry JSON (complete schema + geo-location)
        tele_topic = f"{TOPIC_PREFIX}/{sid}/telemetry"
        tele_payload = json.dumps(reading, ensure_ascii=False)
        self.client.publish(tele_topic, tele_payload, qos=qos, retain=retain)
        count += 1

        # 2. Separate sensor metric topics matching course spec format: {"timestamp": "value", ...}
        if split_topics:
            ts = reading["timestamp"]
            for key, unit in [("temperature", "℃"), ("humidity", "%RH"), ("pressure", "hPa")]:
                t_name = f"{TOPIC_PREFIX}/{sid}/{key}"
                p_obj = {
                    ts: str(reading[key]),
                    "station_id": sid,
                    "station_name": reading["station_name"],
                    "lng": reading["lng"],
                    "lat": reading["lat"],
                    "unit": unit,
                }
                self.client.publish(t_name, json.dumps(p_obj, ensure_ascii=False), qos=qos, retain=retain)
                count += 1

        self.sent_messages += count
        self.last_published = reading
        return count

    def start_publishing(self, req: StartPublishReq) -> Dict:
        if not self.connected or not self.client:
            return {"ok": False, "message": "请先连接 MQTT Broker"}

        self.stop_publishing()
        total = len(self.dataset.records)
        if total == 0:
            return {"ok": False, "message": "数据集为空"}

        self.active_stations = [s for s in req.stations if s in STATIONS_MAP] or ["ST01"]
        self.qos = max(0, min(2, int(req.qos)))
        self.retain = bool(req.retain)
        self.interval_ms = max(10, min(5000, int(req.interval_ms)))
        self.batch_per_tick = max(1, min(100, int(req.batch_per_tick)))
        self.publish_split_topics = bool(req.publish_split_topics)
        self.loop = bool(req.loop)
        self.current_index = max(0, min(total - 1, int(req.start_index)))
        self.end_index = total if req.end_index is None else max(self.current_index + 1, min(total, int(req.end_index)))

        self._stop_evt.clear()
        self.publishing = True
        self.paused = False

        self._log(
            "INFO",
            f"开始数据发布: 站点={','.join(self.active_stations)}, QoS={self.qos}, 间隔={self.interval_ms}ms, 步进={self.batch_per_tick}条/次",
        )

        self._thread = threading.Thread(target=self._publish_loop, daemon=True)
        self._thread.start()
        return {"ok": True, "message": "已开始发布传感器数据"}

    def _publish_loop(self) -> None:
        window_start = time.time()
        window_msgs = 0

        while not self._stop_evt.is_set() and self.connected:
            if self.paused:
                time.sleep(0.1)
                continue

            if self.current_index >= self.end_index:
                if self.loop:
                    self.current_index = 0
                else:
                    self._log("INFO", f"数据集发布完成！累计发送 {self.sent_messages} 条 MQTT 报文。")
                    break

            tick_start = time.time()
            tick_msgs = 0
            last_rec = None
            for _ in range(self.batch_per_tick):
                if self.current_index >= self.end_index or self._stop_evt.is_set():
                    break
                row = self.dataset.records[self.current_index]
                for sid in self.active_stations:
                    reading = self.dataset.get_station_reading(row, sid)
                    tick_msgs += self._publish_reading(
                        reading, self.qos, self.retain, self.publish_split_topics
                    )
                    last_rec = reading
                self.current_index += 1
                self.sent_batches += 1

            window_msgs += tick_msgs
            now = time.time()
            if now - window_start >= 1.0:
                self.publish_rate_mps = round(window_msgs / (now - window_start), 1)
                self.rate_history.append({"time": time.strftime("%H:%M:%S"), "mps": self.publish_rate_mps})
                window_start = now
                window_msgs = 0

            if last_rec and (self.sent_batches % max(1, min(10, self.batch_per_tick)) == 0):
                self._log(
                    "PUB",
                    f"[{last_rec['station_name']}] {last_rec['timestamp']} | T={last_rec['temperature']}℃ H={last_rec['humidity']}%RH P={last_rec['pressure']}hPa",
                    topic=f"{TOPIC_PREFIX}/{last_rec['station_id']}/telemetry",
                )

            elapsed = time.time() - tick_start
            sleep_sec = max(0.0, self.interval_ms / 1000.0 - elapsed)
            if sleep_sec > 0:
                self._stop_evt.wait(timeout=sleep_sec)

        self.publishing = False
        self.paused = False
        self.publish_rate_mps = 0.0

    def pause_toggle(self) -> Dict:
        if not self.publishing:
            return {"ok": False, "message": "当前未处于发布状态"}
        self.paused = not self.paused
        state_str = "已暂停发布" if self.paused else "已恢复发布"
        self._log("INFO", state_str)
        return {"ok": True, "paused": self.paused, "message": state_str}

    def stop_publishing(self) -> Dict:
        self._stop_evt.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self.publishing = False
        self.paused = False
        self.publish_rate_mps = 0.0
        return {"ok": True, "message": "已停止发布"}

    def step_once(self, stations: Optional[List[str]] = None, qos: int = 1, split_topics: bool = True) -> Dict:
        if not self.connected or not self.client:
            return {"ok": False, "message": "请先连接 MQTT Broker"}
        total = len(self.dataset.records)
        if total == 0:
            return {"ok": False, "message": "数据集为空"}
        if self.current_index >= total:
            self.current_index = 0
        row = self.dataset.records[self.current_index]
        target_stations = stations or self.active_stations or ["ST01"]
        sent = 0
        last_rec = None
        for sid in target_stations:
            if sid in STATIONS_MAP:
                rec = self.dataset.get_station_reading(row, sid)
                sent += self._publish_reading(rec, qos, False, split_topics)
                last_rec = rec
        self.current_index += 1
        self.sent_batches += 1
        if last_rec:
            self._log(
                "PUB",
                f"[单步发布] {last_rec['timestamp']} | T={last_rec['temperature']}℃ H={last_rec['humidity']}%RH P={last_rec['pressure']}hPa",
                topic=f"{TOPIC_PREFIX}/{last_rec['station_id']}/telemetry",
            )
        return {"ok": True, "sent": sent, "record": last_rec}

    def publish_manual(self, req: ManualPublishReq) -> Dict:
        if not self.connected or not self.client:
            return {"ok": False, "message": "请先连接 MQTT Broker"}
        st = STATIONS_MAP.get(req.station_id, STATIONS[0])
        ts = req.timestamp.strip() or time.strftime("%Y-%m-%dT%H:%M:%S")
        reading = {
            "station_id": st["station_id"],
            "station_name": st["name"],
            "zone": st["zone"],
            "lng": st["lng"],
            "lat": st["lat"],
            "altitude_m": st["altitude_m"],
            "timestamp": ts,
            "temperature": round(float(req.temperature), 2),
            "humidity": round(float(req.humidity), 2),
            "pressure": round(float(req.pressure), 2),
            "units": {"temperature": "℃", "humidity": "%RH", "pressure": "hPa"},
            "is_interpolated": False,
            "is_anomaly": req.is_anomaly,
            "source": "manual",
        }
        sent = self._publish_reading(reading, max(0, min(2, req.qos)), req.retain, True)
        tag = "异常注入发布" if req.is_anomaly else "手动发布"
        self._log(
            "WARN" if req.is_anomaly else "PUB",
            f"[{tag}] {st['name']} | T={reading['temperature']}℃ H={reading['humidity']}%RH P={reading['pressure']}hPa",
            topic=f"{TOPIC_PREFIX}/{st['station_id']}/telemetry",
        )
        return {"ok": True, "sent": sent, "record": reading}

    def reload_dataset(self, clean_mode: str) -> Dict:
        self.stop_publishing()
        stats = self.dataset.load(clean_mode=clean_mode)
        self.current_index = 0
        self.end_index = len(self.dataset.records)
        self._log("INFO", f"数据集重新加载完成 (清洗模式={clean_mode}, 有效记录={stats['valid_records']})")
        return {"ok": True, "stats": stats}

    def status(self) -> Dict:
        total = len(self.dataset.records)
        pct = round((self.current_index / total) * 100.0, 2) if total > 0 else 0.0
        return {
            "connected": self.connected,
            "broker_host": self.broker_host,
            "broker_port": self.broker_port,
            "client_id": self.client_id,
            "publishing": self.publishing,
            "paused": self.paused,
            "current_index": self.current_index,
            "total_records": total,
            "progress_pct": pct,
            "sent_messages": self.sent_messages,
            "sent_batches": self.sent_batches,
            "publish_rate_mps": self.publish_rate_mps,
            "active_stations": self.active_stations,
            "qos": self.qos,
            "interval_ms": self.interval_ms,
            "batch_per_tick": self.batch_per_tick,
            "last_published": self.last_published,
            "dataset_stats": self.dataset.stats,
            "stations": STATIONS,
            "lan_ips": get_lan_ips(),
            "rate_history": list(self.rate_history),
        }


engine = PublisherEngine()


def create_app() -> FastAPI:
    app = FastAPI(title="MQTT 数据发布端 (Publisher)")
    static_dir = get_static_dir()
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.on_event("shutdown")
    def _on_shutdown():
        engine.disconnect()

    @app.get("/")
    def index():
        return FileResponse(str(static_dir / "publisher.html"))

    @app.get("/api/status")
    def api_status():
        return JSONResponse(engine.status())

    @app.get("/api/logs")
    def api_logs(limit: int = 120):
        return JSONResponse({"logs": list(engine.logs)[-limit:]})

    @app.post("/api/connect")
    def api_connect(req: ConnectReq):
        return JSONResponse(engine.connect(req))

    @app.post("/api/disconnect")
    def api_disconnect():
        return JSONResponse(engine.disconnect())

    @app.post("/api/publish/start")
    def api_start(req: StartPublishReq):
        return JSONResponse(engine.start_publishing(req))

    @app.post("/api/publish/pause")
    def api_pause():
        return JSONResponse(engine.pause_toggle())

    @app.post("/api/publish/stop")
    def api_stop():
        return JSONResponse(engine.stop_publishing())

    @app.post("/api/publish/step")
    def api_step(qos: int = 1, stations: str = "", split: bool = True):
        return JSONResponse(engine.step_once(stations.split(",") if stations else None, qos, split))

    @app.post("/api/publish/reset")
    def api_reset():
        engine.stop_publishing()
        engine.current_index = 0
        engine.sent_messages = 0
        engine.sent_batches = 0
        return JSONResponse({"ok": True, "message": "发布进度已重置"})

    @app.post("/api/publish/manual")
    def api_manual(req: ManualPublishReq):
        return JSONResponse(engine.publish_manual(req))

    @app.post("/api/dataset/clean_mode")
    def api_clean_mode(req: CleanModeReq):
        return JSONResponse(engine.reload_dataset(req.clean_mode))

    return app


app = create_app()
