"""Smoke test verifying all 4 packaged standalone .exe binaries work end-to-end."""

import subprocess
import time
from pathlib import Path
import requests

DIST_EXE = Path(__file__).resolve().parents[1] / "dist_release" / "可执行文件"


def wait_http(url: str, timeout: float = 20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(url, timeout=1.5)
            if r.status_code == 200:
                return r
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError(f"Packaged exe did not become ready: {url}")


def main():
    procs = []
    try:
        bins = [
            ("MQTT_Broker", DIST_EXE / "MQTT_Broker" / "MQTT_Broker.exe", "http://127.0.0.1:8000/api/status"),
            ("MQTT_Publisher", DIST_EXE / "MQTT_Publisher" / "MQTT_Publisher.exe", "http://127.0.0.1:8001/api/status"),
            ("MQTT_Subscriber", DIST_EXE / "MQTT_Subscriber" / "MQTT_Subscriber.exe", "http://127.0.0.1:8002/api/snapshot"),
            ("MQTT_DataAnalysis", DIST_EXE / "MQTT_DataAnalysis" / "MQTT_DataAnalysis.exe", "http://127.0.0.1:8003/api/status"),
        ]
        for name, exe, _ in bins:
            assert exe.exists(), f"Missing executable: {exe}"
            p = subprocess.Popen(
                [str(exe), "--no-browser"],
                cwd=str(exe.parent),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            procs.append((name, p))

        for name, _, url in bins:
            wait_http(url, timeout=25.0)
            print(f"[EXE OK] {name} ready: {url}")

        # Verify Broker running Mosquitto
        b = requests.get("http://127.0.0.1:8000/api/status", timeout=5).json()
        assert b["running"], f"Broker exe not running: {b}"
        print(f"[EXE OK] Broker engine={b['engine']}, port={b['port']}")

        # Connect all 3 clients to Broker
        assert requests.post("http://127.0.0.1:8002/api/connect", json={"broker_host": "127.0.0.1", "broker_port": 1883}, timeout=8).json()["ok"]
        assert requests.post("http://127.0.0.1:8003/api/connect", json={"broker_host": "127.0.0.1", "broker_port": 1883}, timeout=8).json()["ok"]
        assert requests.post("http://127.0.0.1:8001/api/connect", json={"broker_host": "127.0.0.1", "broker_port": 1883}, timeout=8).json()["ok"]

        # Step publish + seed + forecast on packaged analysis exe
        assert requests.post("http://127.0.0.1:8001/api/publish/step?qos=1", timeout=5).json()["ok"]
        time.sleep(1.0)
        snap = requests.get("http://127.0.0.1:8002/api/snapshot", timeout=5).json()
        assert snap["received_count"] > 0, f"Subscriber exe received 0 msgs: {snap}"
        print(f"[EXE OK] Subscriber exe live received={snap['received_count']}")

        seed = requests.post("http://127.0.0.1:8003/api/db/seed", json={"stations": ["ST01"], "max_records": 8222}, timeout=20).json()
        assert seed["ok"], seed
        fc = requests.post("http://127.0.0.1:8003/api/forecast", json={
            "station_id": "ST01", "metric": "temperature", "model_type": "ensemble", "test_ratio": 0.2, "horizon_hours": 72
        }, timeout=30).json()
        assert "metrics" in fc and fc["metrics"]["r2"] > 0.95, fc
        print(f"[EXE OK] Analysis exe forecast temperature R2={fc['metrics']['r2']}, RMSE={fc['metrics']['rmse']}")
        print("\n=== ALL 4 STANDALONE .EXE BINARIES VERIFIED ===")
    finally:
        for _, p in procs:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        subprocess.run(["taskkill", "/F", "/IM", "mosquitto.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
