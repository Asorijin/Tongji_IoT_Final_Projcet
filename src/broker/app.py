"""MQTT Broker Control Panel (Port 8000).

Manages Eclipse Mosquitto (recommended by course spec) with a built-in pure-Python
MQTT 3.1.1 fallback, exposes LAN IPv4 addresses for cross-host deployment,
and streams live Broker logs to the browser dashboard.
"""

from collections import deque
import os
from pathlib import Path
import subprocess
import threading
import time
from typing import Deque, Dict, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.common.config import DEFAULT_MQTT_PORT, get_broker_dir, get_static_dir
from src.common.mqtt_broker_embedded import EmbeddedMQTTBroker
from src.common.net_utils import get_lan_ips, is_port_open


class BrokerConfigReq(BaseModel):
    engine: str = "mosquitto"  # 'mosquitto' | 'embedded'
    port: int = DEFAULT_MQTT_PORT


class BrokerManager:
    def __init__(self):
        self.engine: str = "mosquitto"
        self.port: int = DEFAULT_MQTT_PORT
        self.mosq_proc: Optional[subprocess.Popen] = None
        self.embedded: Optional[EmbeddedMQTTBroker] = None
        self.logs: Deque[str] = deque(maxlen=400)
        self.started_at: Optional[float] = None
        self._lock = threading.Lock()

    def _append_log(self, line: str) -> None:
        self.logs.append(line.rstrip())

    def _find_mosquitto_exe(self) -> Optional[Path]:
        broker_dir = get_broker_dir()
        exe = broker_dir / "mosquitto.exe"
        if exe.exists():
            return exe
        return None

    def _write_runtime_conf(self, port: int) -> Path:
        broker_dir = get_broker_dir()
        broker_dir.mkdir(parents=True, exist_ok=True)
        conf_path = broker_dir / "mosquitto_runtime.conf"
        conf_text = (
            f"listener {port} 0.0.0.0\n"
            "protocol mqtt\n"
            "allow_anonymous true\n"
            "persistence false\n"
            "log_dest stdout\n"
            "log_type error\n"
            "log_type warning\n"
            "log_type notice\n"
            "log_type information\n"
            "connection_messages true\n"
            "log_timestamp true\n"
            "log_timestamp_format %Y-%m-%d %H:%M:%S\n"
        )
        conf_path.write_text(conf_text, encoding="utf-8")
        return conf_path

    def is_running(self) -> bool:
        if self.mosq_proc is not None and self.mosq_proc.poll() is None:
            return True
        if self.embedded is not None and self.embedded.is_running:
            return True
        return False

    def start(self, engine: str = "mosquitto", port: int = DEFAULT_MQTT_PORT) -> Dict:
        with self._lock:
            if self.is_running():
                return {"ok": True, "message": "MQTT Broker 已在运行中", "status": self.status()}

            if is_port_open("127.0.0.1", port, timeout=0.4):
                self._append_log(f"[{time.strftime('%H:%M:%S')}] 端口 {port} 已被外部 Broker 占用，可直接连接使用。")
                self.port = port
                return {
                    "ok": True,
                    "message": f"检测到端口 {port} 已有 MQTT 服务在监听（外部实例）",
                    "status": self.status(),
                }

            self.port = port
            mosq_exe = self._find_mosquitto_exe()
            if engine == "mosquitto" and mosq_exe is not None:
                conf = self._write_runtime_conf(port)
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                self.mosq_proc = subprocess.Popen(
                    [str(mosq_exe), "-c", str(conf), "-v"],
                    cwd=str(mosq_exe.parent),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=creationflags,
                )
                self.engine = "mosquitto"
                self.started_at = time.time()
                self._append_log(f"[{time.strftime('%H:%M:%S')}] 启动 Eclipse Mosquitto 代理 (0.0.0.0:{port}) ...")

                def _reader(proc: subprocess.Popen):
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        self._append_log(line)
                    code = proc.wait()
                    self._append_log(f"[{time.strftime('%H:%M:%S')}] Mosquitto 进程已退出 (code={code})")

                threading.Thread(target=_reader, args=(self.mosq_proc,), daemon=True).start()
                time.sleep(0.5)
                if self.mosq_proc.poll() is not None:
                    self._append_log(f"[{time.strftime('%H:%M:%S')}] Mosquitto 启动失败，自动切换至内置 MQTT 3.1.1 代理...")
                    self.mosq_proc = None
                else:
                    return {"ok": True, "message": f"Eclipse Mosquitto 已在端口 {port} 启动", "status": self.status()}

            # Fallback or explicit embedded engine
            self.embedded = EmbeddedMQTTBroker(host="0.0.0.0", port=port, log_callback=self._append_log)
            self.embedded.start()
            self.engine = "embedded"
            self.started_at = time.time()
            return {"ok": True, "message": f"内置 MQTT 3.1.1 代理已在端口 {port} 启动", "status": self.status()}

    def stop(self) -> Dict:
        with self._lock:
            if self.mosq_proc is not None and self.mosq_proc.poll() is None:
                self.mosq_proc.terminate()
                try:
                    self.mosq_proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    self.mosq_proc.kill()
                self.mosq_proc = None
                self._append_log(f"[{time.strftime('%H:%M:%S')}] Eclipse Mosquitto 已停止。")
            if self.embedded is not None and self.embedded.is_running:
                self.embedded.stop()
                self.embedded = None
            self.started_at = None
            return {"ok": True, "message": "MQTT Broker 已停止", "status": self.status()}

    def status(self) -> Dict:
        running = self.is_running()
        external = (not running) and is_port_open("127.0.0.1", self.port, timeout=0.3)
        mosq_exe = self._find_mosquitto_exe()
        extra = self.embedded.get_stats() if (self.embedded and self.embedded.is_running) else {}
        return {
            "running": running or external,
            "managed": running,
            "external_detected": external,
            "engine": self.engine if running else ("external" if external else "stopped"),
            "mosquitto_available": mosq_exe is not None,
            "mosquitto_path": str(mosq_exe) if mosq_exe else "",
            "port": self.port,
            "lan_ips": get_lan_ips(),
            "uptime_sec": int(time.time() - self.started_at) if (self.started_at and running) else 0,
            "embedded_stats": extra,
            "log_count": len(self.logs),
        }


manager = BrokerManager()


def create_app() -> FastAPI:
    app = FastAPI(title="MQTT Broker 控制中心")
    static_dir = get_static_dir()
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.on_event("startup")
    def _on_startup():
        # Auto-start Mosquitto on launch so demo works immediately
        try:
            manager.start(engine="mosquitto", port=DEFAULT_MQTT_PORT)
        except Exception as exc:
            manager._append_log(f"[Startup] 自动启动失败: {exc}")

    @app.on_event("shutdown")
    def _on_shutdown():
        manager.stop()

    @app.get("/")
    def index():
        return FileResponse(str(static_dir / "broker.html"))

    @app.get("/api/status")
    def api_status():
        return JSONResponse(manager.status())

    @app.get("/api/logs")
    def api_logs(limit: int = 200):
        return JSONResponse({"logs": list(manager.logs)[-limit:]})

    @app.post("/api/start")
    def api_start(req: BrokerConfigReq):
        try:
            return JSONResponse(manager.start(engine=req.engine, port=req.port))
        except Exception as exc:
            return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)

    @app.post("/api/stop")
    def api_stop():
        return JSONResponse(manager.stop())

    @app.post("/api/logs/clear")
    def api_clear_logs():
        manager.logs.clear()
        return JSONResponse({"ok": True})

    return app


app = create_app()
