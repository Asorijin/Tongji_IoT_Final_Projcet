"""Run identical source / frozen tests on isolated ports and a disposable SQLite DB."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import requests

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist_release" / "可执行文件"
NODES = ["broker", "publisher", "subscriber", "analysis"]
BINS = ["MQTT_Broker", "MQTT_Publisher", "MQTT_Subscriber", "MQTT_DataAnalysis"]


def ports():
    with ExitStack() as stack:
        socks = [stack.enter_context(socket.socket()) for _ in range(5)]
        for sock in socks:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in socks]


def wait_for(check, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = check()
            if value:
                return value
        except requests.ConnectionError as exc:
            if time.monotonic() + 3 >= deadline:
                raise TimeoutError(str(exc)) from exc
        time.sleep(0.15)
    raise TimeoutError(check)


def main(frozen=False):
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    mqtt_port, *web = ports()
    http = requests.Session()
    http.trust_env = False

    def url(i, path):
        return f"http://127.0.0.1:{web[i]}/api/{path}"

    def get(i, path="status"):
        response = http.get(url(i, path), timeout=10)
        response.raise_for_status()
        return response.json()

    def post(i, path, **params):
        response = http.post(url(i, path), json=params, timeout=90)
        response.raise_for_status()
        obj = response.json()
        assert obj.get("ok", True) and "error" not in obj, obj
        return obj

    def snapshot():
        return get(2, "snapshot")

    with tempfile.TemporaryDirectory(dir=cache) as temp:
        env = dict(os.environ, IOT_STORAGE_DIR=temp, IOT_MQTT_PORT=str(mqtt_port))
        processes = []
        try:
            for i, name in enumerate(NODES):
                exe = DIST / BINS[i] / (BINS[i] + ".exe")
                cmd = [exe] if frozen else [sys.executable, ROOT / f"run_{name}.py"]
                processes.append(subprocess.Popen(
                    [*cmd, "--no-browser", "--port", str(web[i])], env=env,
                    cwd=exe.parent if frozen else ROOT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                ))
            for i, proc in enumerate(processes):
                def ready():
                    if proc.poll() is not None:
                        raise RuntimeError(f"{NODES[i]} exited: {proc.returncode}")
                    return http.get(f"http://127.0.0.1:{web[i]}/", timeout=3).ok
                print("waiting", NODES[i], web[i], flush=True)
                wait_for(ready, 60)
            broker = get(0)
            assert broker["engine"] == "mosquitto" and broker["managed"], broker
            host = os.getenv("IOT_TEST_HOST", "127.0.0.1")
            print("Mosquitto", host, mqtt_port)
            for i in (2, 3, 1):
                post(i, "connect", broker_host=host, broker_port=mqtt_port)
            assert Path(get(3)["db_summary"]["db_path"]).parent.resolve() == Path(temp).resolve()
            time.sleep(0.3)
            post(1, "publish/start", interval_ms=100, batch_per_tick=2, qos=1,
                 stations=[f"ST0{i}" for i in range(1, 6)])
            wait_for(lambda: get(3)["db_summary"]["total_rows"] >= 30)
            post(1, "publish/stop")
            wait_for(lambda: sum(s["online"] for s in snapshot()["stations"]) == 5)
            time.sleep(0.8)
            rows = get(3)["db_summary"]["total_rows"]
            assert rows > 0 and len(snapshot()["history"]) * 5 == rows
            print("MQTT -> SQLite and merged history", rows)
            topic = "iot/region/+/temperature"
            post(2, "subscribe", topic=topic, replace=True)
            time.sleep(0.3)
            post(1, "publish/manual", station_id="ST01", temperature=34.8,
                 humidity=97.5, pressure=982, is_anomaly=True)
            wait_for(lambda: snapshot()["alerts"])
            post(1, "publish/step?stations=ST01")
            wait_for(lambda: len(snapshot()["history"]) >= 2)
            snap = snapshot()
            assert list(snap["subscriptions"]) == [topic]
            assert all(m["topic"].endswith("/temperature") for m in snap["messages"])
            assert snap["history"][0]["temperature"] == 34.8 and snap["history"][0]["humidity"] is None
            assert snap["stations"][0]["alert_active"]
            wait_for(lambda: get(3)["skipped"] >= 1)
            time.sleep(0.5)
            assert get(3)["db_summary"]["total_rows"] == rows + 1
            post(2, "disconnect")
            assert not any(st["online"] for st in snapshot()["stations"])
            print("Exclusive filter, anomaly isolation, alert and disconnect OK")
            seeded = post(3, "db/seed")
            assert seeded["processed"] == 41110 and seeded["inserted"] == 41110 - rows - 1, seeded
            assert post(3, "db/seed", stations=["ST01"])["inserted"] == 0
            hist = get(3, "history")
            corr = get(3, "correlation")
            assert hist["count"] == 8222 and corr["pearson_matrix"][0][1] == -0.533
            summary = {}
            for metric in ("temperature", "humidity", "pressure"):
                fc = post(3, "forecast", metric=metric, horizon_hours=72)
                bt = fc["backtest"]
                assert fc["forecast_start"] == "2014-06-09 00:00"
                assert bt["timestamps"][0] == "2014-06-06 00:00"
                assert len(bt["predicted"]) == bt["observed"] == 72
                assert fc["metrics"]["r2"] > 0.90 and bt["rmse"] > 0
                summary[metric] = {key: fc[key] for key in ("metrics", "model_comparison", "future_summary")}
                summary[metric]["backtest"] = {k: bt[k] for k in ("rmse", "mae", "r2", "observed")}
                print(metric, fc["metrics"], "72h", summary[metric]["backtest"])
            csv = http.get(url(3, "db/export.csv?station_id=ST01"), timeout=10)
            assert len(csv.text.splitlines()) == 8223
            for pair in corr["pairs"].values():
                pair.pop("points")
                pair.pop("regression_line")
            if not frozen:
                (cache / "verified_metrics.json").write_text(json.dumps({
                    "history_stats": hist["stats"], "correlation": corr, "forecast": summary,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
            post(3, "db/clear")
            assert get(3)["db_summary"]["total_rows"] == 0
        finally:
            for i in (1, 2, 3, 0):
                if i >= len(processes):
                    continue
                proc = processes[i]
                (Path(temp) / f"stop-{web[i]}").touch()
                try:
                    proc.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=10)
            http.close()
        assert all(p.returncode == 0 for p in processes)
        print("PASS", "EXE" if frozen else "source", "including graceful shutdown")


if __name__ == "__main__":
    main()
