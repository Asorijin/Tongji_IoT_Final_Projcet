"""MQTT Subscriber Real-Time Monitor GUI Service (Port 8002).

Connects to any local or LAN MQTT Broker, supports dynamic MQTT 3.1.1 topic filters
(including '+' and '#' wildcards), tracks real-time station telemetry with interactive
geo-location metadata, live streaming charts, and configurable threshold alerts.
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
from src.common.net_utils import get_lan_ips


class SubConnectReq(BaseModel):
    broker_host: str = "127.0.0.1"
    broker_port: int = DEFAULT_MQTT_PORT
    client_id: str = "iot_subscriber_01"
    clean_session: bool = True
    username: str = ""
    password: str = ""


class TopicReq(BaseModel):
    topic: str
    qos: int = 1


class AlertThresholdReq(BaseModel):
    temp_high: float = 24.0
    temp_low: float = 0.0
    hum_high: float = 95.0
    hum_low: float = 20.0
    pres_high: float = 1035.0
    pres_low: float = 990.0


class SubscriberEngine:
    def __init__(self):
        self.client: Optional[mqtt.Client] = None
        self.connected = False
        self.broker_host = "127.0.0.1"
        self.broker_port = DEFAULT_MQTT_PORT
        self.client_id = "iot_subscriber_01"
        self.subscriptions: Dict[str, int] = {}

        self.received_count = 0
        self.messages: Deque[Dict] = deque(maxlen=300)
        self.alerts: Deque[Dict] = deque(maxlen=100)

        # Latest reading per station (pre-populated with static metadata)
        self.station_latest: Dict[str, Dict] = {
            st["station_id"]: {
                **st,
                "online": False,
                "temperature": None,
                "humidity": None,
                "pressure": None,
                "timestamp": "",
                "msg_count": 0,
                "alert_active": False,
            }
            for st in STATIONS
        }
        # Rolling time-series buffer per station for real-time ECharts plot
        self.station_history: Dict[str, Deque[Dict]] = {
            st["station_id"]: deque(maxlen=180) for st in STATIONS
        }

        self.thresholds = AlertThresholdReq()
        self._lock = threading.Lock()

    def _check_alerts(self, rec: Dict) -> List[str]:
        reasons = []
        t = rec.get("temperature")
        h = rec.get("humidity")
        p = rec.get("pressure")
        th = self.thresholds
        if t is not None:
            if t > th.temp_high:
                reasons.append(f"高温告警 ({t}℃ > {th.temp_high}℃)")
            elif t < th.temp_low:
                reasons.append(f"低温告警 ({t}℃ < {th.temp_low}℃)")
        if h is not None:
            if h > th.hum_high:
                reasons.append(f"高湿告警 ({h}%RH > {th.hum_high}%RH)")
            elif h < th.hum_low:
                reasons.append(f"干燥告警 ({h}%RH < {th.hum_low}%RH)")
        if p is not None:
            if p > th.pres_high:
                reasons.append(f"高压告警 ({p}hPa > {th.pres_high}hPa)")
            elif p < th.pres_low:
                reasons.append(f"低压告警 ({p}hPa < {th.pres_low}hPa)")
        return reasons

    def _ingest_message(self, topic: str, payload_str: str, qos: int, retain: bool) -> None:
        now_str = time.strftime("%H:%M:%S")
        parsed = None
        try:
            parsed = json.loads(payload_str)
        except Exception:
            parsed = None

        with self._lock:
            self.received_count += 1
            self.messages.append({
                "seq": self.received_count,
                "recv_time": now_str,
                "topic": topic,
                "qos": qos,
                "retain": retain,
                "payload": payload_str[:240],
            })

            if not isinstance(parsed, dict):
                return

            parts = topic.split("/")
            sid = parsed.get("station_id") or (parts[2] if len(parts) >= 4 else "ST01")
            if sid not in self.station_latest:
                self.station_latest[sid] = {
                    "station_id": sid,
                    "name": parsed.get("station_name", sid),
                    "zone": parsed.get("zone", "自定义监测区"),
                    "lng": float(parsed.get("lng", 121.22)),
                    "lat": float(parsed.get("lat", 31.30)),
                    "altitude_m": float(parsed.get("altitude_m", 6.0)),
                    "description": "动态发现监测节点",
                    "online": True,
                    "temperature": None,
                    "humidity": None,
                    "pressure": None,
                    "timestamp": "",
                    "msg_count": 0,
                    "alert_active": False,
                }
                self.station_history[sid] = deque(maxlen=180)

            st = self.station_latest[sid]

            if topic.endswith("/meta"):
                for k in ["name", "zone", "lng", "lat", "altitude_m", "description"]:
                    if k in parsed:
                        st[k] = parsed[k]
                return

            if topic.endswith("/telemetry") or (
                "temperature" in parsed and "humidity" in parsed and "pressure" in parsed
            ):
                st["online"] = True
                st["temperature"] = parsed.get("temperature")
                st["humidity"] = parsed.get("humidity")
                st["pressure"] = parsed.get("pressure")
                st["timestamp"] = parsed.get("timestamp", now_str)
                st["msg_count"] += 1
                if "lng" in parsed and "lat" in parsed:
                    st["lng"] = float(parsed["lng"])
                    st["lat"] = float(parsed["lat"])

                self.station_history[sid].append({
                    "timestamp": st["timestamp"],
                    "temperature": st["temperature"],
                    "humidity": st["humidity"],
                    "pressure": st["pressure"],
                })

                reasons = self._check_alerts(parsed)
                st["alert_active"] = len(reasons) > 0
                if reasons:
                    self.alerts.append({
                        "time": now_str,
                        "sensor_ts": st["timestamp"],
                        "station_id": sid,
                        "station_name": st["name"],
                        "reasons": "；".join(reasons),
                    })
            else:
                # Single-metric split topic: {"2014-02-13T...": "3.0", "station_id": ...}
                metric_key = parts[-1] if parts else ""
                if metric_key in ("temperature", "humidity", "pressure"):
                    for k, v in parsed.items():
                        if k not in ("station_id", "station_name", "lng", "lat", "unit"):
                            try:
                                val = float(v)
                                st["online"] = True
                                st[metric_key] = val
                                st["timestamp"] = k
                                st["msg_count"] += 1
                            except Exception:
                                pass
                            break

    def connect(self, req: SubConnectReq) -> Dict:
        self.disconnect()
        self.broker_host = req.broker_host.strip() or "127.0.0.1"
        self.broker_port = int(req.broker_port)
        self.client_id = req.client_id.strip() or "iot_subscriber_01"

        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            protocol=mqtt.MQTTv311,
            clean_session=req.clean_session,
        )
        if req.username:
            client.username_pw_set(req.username, req.password)

        connect_evt = threading.Event()
        err_msg: List[str] = []

        def on_connect(c, userdata, flags, reason_code, properties):
            if reason_code == 0:
                self.connected = True
                # Auto-subscribe to default topic on fresh connect
                default_topic = f"{TOPIC_PREFIX}/#"
                if not self.subscriptions:
                    self.subscriptions[default_topic] = 1
                for t, q in list(self.subscriptions.items()):
                    c.subscribe(t, qos=q)
            else:
                err_msg.append(f"Broker 拒绝连接: reason_code={reason_code}")
            connect_evt.set()

        def on_disconnect(c, userdata, disconnect_flags, reason_code, properties):
            self.connected = False

        def on_message(c, userdata, msg):
            try:
                payload_str = msg.payload.decode("utf-8", errors="replace")
            except Exception:
                payload_str = str(msg.payload)
            self._ingest_message(msg.topic, payload_str, msg.qos, msg.retain)

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message

        try:
            client.connect(self.broker_host, self.broker_port, keepalive=60)
            client.loop_start()
        except Exception as exc:
            return {"ok": False, "message": f"无法连接到 {self.broker_host}:{self.broker_port} ({exc})"}

        connect_evt.wait(timeout=4.0)
        if not self.connected:
            client.loop_stop()
            return {"ok": False, "message": err_msg[0] if err_msg else "连接 Broker 超时"}

        self.client = client
        return {"ok": True, "message": f"成功连接至 {self.broker_host}:{self.broker_port}"}

    def disconnect(self) -> Dict:
        if self.client is not None:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass
            self.client = None
        self.connected = False
        return {"ok": True, "message": "已断开连接"}

    def subscribe(self, topic: str, qos: int = 1) -> Dict:
        topic = topic.strip()
        if not topic:
            return {"ok": False, "message": "主题过滤器不能为空"}
        if not self.connected or not self.client:
            return {"ok": False, "message": "请先连接 MQTT Broker"}
        q = max(0, min(2, int(qos)))
        self.client.subscribe(topic, qos=q)
        self.subscriptions[topic] = q
        return {"ok": True, "message": f"已订阅主题 '{topic}' (QoS {q})", "subscriptions": self.subscriptions}

    def unsubscribe(self, topic: str) -> Dict:
        topic = topic.strip()
        if self.connected and self.client:
            self.client.unsubscribe(topic)
        self.subscriptions.pop(topic, None)
        return {"ok": True, "message": f"已取消订阅 '{topic}'", "subscriptions": self.subscriptions}

    def clear_buffers(self) -> Dict:
        with self._lock:
            self.received_count = 0
            self.messages.clear()
            self.alerts.clear()
            for sid in self.station_history:
                self.station_history[sid].clear()
                self.station_latest[sid]["msg_count"] = 0
                self.station_latest[sid]["alert_active"] = False
        return {"ok": True, "message": "已清空实时缓存"}

    def snapshot(self, station_id: str = "ST01") -> Dict:
        with self._lock:
            hist = list(self.station_history.get(station_id, []))
            return {
                "connected": self.connected,
                "broker_host": self.broker_host,
                "broker_port": self.broker_port,
                "client_id": self.client_id,
                "subscriptions": self.subscriptions,
                "received_count": self.received_count,
                "stations": list(self.station_latest.values()),
                "selected_station": station_id,
                "history": hist,
                "messages": list(self.messages)[-80:][::-1],
                "alerts": list(self.alerts)[-30:][::-1],
                "thresholds": self.thresholds.model_dump(),
                "lan_ips": get_lan_ips(),
            }


engine = SubscriberEngine()


def create_app() -> FastAPI:
    app = FastAPI(title="MQTT 实时订阅监控端 (Subscriber)")
    static_dir = get_static_dir()
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.on_event("shutdown")
    def _on_shutdown():
        engine.disconnect()

    @app.get("/")
    def index():
        return FileResponse(str(static_dir / "subscriber.html"))

    @app.get("/api/snapshot")
    def api_snapshot(station_id: str = "ST01"):
        return JSONResponse(engine.snapshot(station_id=station_id))

    @app.post("/api/connect")
    def api_connect(req: SubConnectReq):
        return JSONResponse(engine.connect(req))

    @app.post("/api/disconnect")
    def api_disconnect():
        return JSONResponse(engine.disconnect())

    @app.post("/api/subscribe")
    def api_subscribe(req: TopicReq):
        return JSONResponse(engine.subscribe(req.topic, req.qos))

    @app.post("/api/unsubscribe")
    def api_unsubscribe(req: TopicReq):
        return JSONResponse(engine.unsubscribe(req.topic))

    @app.post("/api/thresholds")
    def api_thresholds(req: AlertThresholdReq):
        engine.thresholds = req
        return JSONResponse({"ok": True, "thresholds": req.model_dump()})

    @app.post("/api/clear")
    def api_clear():
        return JSONResponse(engine.clear_buffers())

    return app


app = create_app()
