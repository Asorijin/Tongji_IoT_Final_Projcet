"""End-to-end automated integration test across all 4 independent IoT nodes."""

import json
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"


def wait_http(url: str, timeout: float = 15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(url, timeout=1.5)
            if r.status_code == 200:
                return r
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError(f"Service did not become ready: {url}")


def main():
    procs = []
    try:
        scripts = [
            ("broker", ROOT / "run_broker.py", "http://127.0.0.1:8000/api/status"),
            ("publisher", ROOT / "run_publisher.py", "http://127.0.0.1:8001/api/status"),
            ("subscriber", ROOT / "run_subscriber.py", "http://127.0.0.1:8002/api/snapshot"),
            ("analysis", ROOT / "run_analysis.py", "http://127.0.0.1:8003/api/status"),
        ]
        for name, script, health_url in scripts:
            p = subprocess.Popen(
                [str(PYTHON), str(script), "--no-browser"],
                cwd=str(ROOT),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            procs.append((name, p))

        for name, _, url in scripts:
            wait_http(url, timeout=20.0)
            print(f"[OK] {name} HTTP ready: {url}")

        # 1. Verify Broker running (Mosquitto 2.1.4)
        b_st = requests.get("http://127.0.0.1:8000/api/status", timeout=5).json()
        assert b_st["running"], f"Broker not running: {b_st}"
        print(f"[OK] Broker active: engine={b_st['engine']}, port={b_st['port']}, lan_ips={b_st['lan_ips']}")

        # 2. Verify all 4 HTML pages load cleanly
        for port in (8000, 8001, 8002, 8003):
            r = requests.get(f"http://127.0.0.1:{port}/", timeout=5)
            assert r.status_code == 200 and "<html" in r.text.lower()
        print("[OK] All 4 Web GUI pages serve HTTP 200")

        # 3. Clear DB first to prove real live MQTT ingestion
        requests.post("http://127.0.0.1:8003/api/db/clear", timeout=5)

        # 4. Connect Subscriber & Analysis & Publisher to Mosquitto
        r_sub = requests.post("http://127.0.0.1:8002/api/connect", json={"broker_host": "127.0.0.1", "broker_port": 1883}, timeout=8).json()
        assert r_sub["ok"], r_sub
        r_ana = requests.post("http://127.0.0.1:8003/api/connect", json={"broker_host": "127.0.0.1", "broker_port": 1883}, timeout=8).json()
        assert r_ana["ok"], r_ana
        r_pub = requests.post("http://127.0.0.1:8001/api/connect", json={"broker_host": "127.0.0.1", "broker_port": 1883}, timeout=8).json()
        assert r_pub["ok"], r_pub
        print("[OK] Publisher, Subscriber, and Analysis all connected to MQTT Broker")

        # 5. Start live publishing for 2.5 seconds + inject 1 anomaly
        r_start = requests.post("http://127.0.0.1:8001/api/publish/start", json={
            "stations": ["ST01", "ST02", "ST03", "ST04", "ST05"],
            "qos": 1,
            "interval_ms": 80,
            "batch_per_tick": 4,
            "publish_split_topics": True,
        }, timeout=5).json()
        assert r_start["ok"], r_start
        time.sleep(2.2)
        requests.post("http://127.0.0.1:8001/api/publish/stop", timeout=5)

        # Inject anomaly alert
        r_anom = requests.post("http://127.0.0.1:8001/api/publish/manual", json={
            "station_id": "ST03",
            "temperature": 35.2,
            "humidity": 98.0,
            "pressure": 981.5,
            "qos": 1,
            "is_anomaly": True,
        }, timeout=5).json()
        assert r_anom["ok"], r_anom
        time.sleep(1.0)

        # 6. Verify Subscriber live telemetry + 5 online stations + alert triggered
        snap = requests.get("http://127.0.0.1:8002/api/snapshot?station_id=ST01", timeout=5).json()
        online_sts = [s["station_id"] for s in snap["stations"] if s["online"]]
        assert snap["received_count"] > 50, f"Too few messages received: {snap['received_count']}"
        assert len(online_sts) == 5, f"Expected 5 online stations, got {online_sts}"
        assert len(snap["alerts"]) >= 1, "Expected anomaly alert in Subscriber"
        print(f"[OK] Subscriber verified: recv={snap['received_count']}, online_stations={online_sts}, alerts={len(snap['alerts'])}")

        # 7. Verify Analysis live MQTT -> SQLite ingestion
        a_st = requests.get("http://127.0.0.1:8003/api/status", timeout=5).json()
        assert a_st["ingested_live_count"] > 20, f"Analysis live ingest too low: {a_st['ingested_live_count']}"
        assert a_st["db_summary"]["total_rows"] > 20, f"SQLite rows too low: {a_st['db_summary']['total_rows']}"
        print(f"[OK] Live MQTT -> SQLite verified: live_ingested={a_st['ingested_live_count']}, db_rows={a_st['db_summary']['total_rows']}")

        # 8. Seed full historical dataset & verify History, Correlation, Forecasting, CSV Export
        r_seed = requests.post("http://127.0.0.1:8003/api/db/seed", json={"stations": ["ST01", "ST02", "ST03", "ST04", "ST05"], "max_records": 8222}, timeout=30).json()
        assert r_seed["ok"] and r_seed["inserted"] == 8222 * 5, r_seed
        print(f"[OK] Full SQLite seed verified: inserted={r_seed['inserted']}")

        hist = requests.get("http://127.0.0.1:8003/api/history?station_id=ST01&ma_window=12", timeout=10).json()
        assert hist["count"] >= 8222
        print(f"[OK] History overview verified: count={hist['count']}, temp_mean={hist['stats']['temperature']['mean']}")

        corr = requests.get("http://127.0.0.1:8003/api/correlation?station_id=ST01", timeout=10).json()
        assert "pearson_matrix" in corr
        print(f"[OK] Correlation verified: r(T,H)={corr['pearson_matrix'][0][1]}, r(H,P)={corr['pearson_matrix'][1][2]}")

        results_summary = {}
        for metric in ("temperature", "humidity", "pressure"):
            fc = requests.post("http://127.0.0.1:8003/api/forecast", json={
                "station_id": "ST01",
                "metric": metric,
                "model_type": "ensemble",
                "test_ratio": 0.2,
                "horizon_hours": 72,
            }, timeout=30).json()
            assert "metrics" in fc and fc["metrics"]["r2"] > 0.90, f"Forecast failed/low R2 for {metric}: {fc}"
            results_summary[metric] = {
                "metrics": fc["metrics"],
                "model_comparison": fc["model_comparison"],
                "future_summary": fc["future_summary"],
            }
            print(f"[OK] Forecast {metric}: R2={fc['metrics']['r2']}, RMSE={fc['metrics']['rmse']}, MAE={fc['metrics']['mae']}, future={fc['future_summary']}")

        csv_r = requests.get("http://127.0.0.1:8003/api/db/export.csv?station_id=ST01", timeout=15)
        assert csv_r.status_code == 200 and len(csv_r.text.splitlines()) > 8000
        print(f"[OK] CSV export verified: {len(csv_r.text.splitlines())} lines")

        # Save verified metrics JSON for documentation generation
        (ROOT / ".cache" / "verified_metrics.json").write_text(
            json.dumps({
                "broker": b_st,
                "history_stats": hist["stats"],
                "correlation": {
                    "pearson_matrix": corr["pearson_matrix"],
                    "spearman_matrix": corr["spearman_matrix"],
                    "pairs": {k: {kk: vv for kk, vv in v.items() if kk not in ("points", "regression_line")} for k, v in corr["pairs"].items()},
                    "insights": corr["insights"],
                },
                "forecast": results_summary,
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print("\n=== ALL END-TO-END TESTS PASSED SUCCESSFULLY ===")
    finally:
        for name, p in procs:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        # Ensure mosquitto child is stopped if still alive
        subprocess.run(["taskkill", "/F", "/IM", "mosquitto.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
