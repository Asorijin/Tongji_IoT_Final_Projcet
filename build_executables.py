"""Build all 4 standalone Windows executables strictly on E: drive (zero C: cache/temp)."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
VENV_PYINSTALLER = ROOT / ".venv" / "Scripts" / "pyinstaller.exe"
CACHE_DIR = ROOT / ".cache" / "pyinstaller"
BUILD_DIR = CACHE_DIR / "build"
SPEC_DIR = CACHE_DIR / "spec"
DIST_DIR = ROOT / "dist_release" / "可执行文件"

TARGETS = [
    {
        "name": "MQTT_Broker",
        "script": ROOT / "run_broker.py",
        "excludes": ["numpy", "scipy", "sklearn", "docx", "lxml", "tkinter", "matplotlib"],
        "hidden": ["uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto", "uvicorn.protocols", "uvicorn.protocols.http", "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto", "uvicorn.lifespan", "uvicorn.lifespan.on"],
    },
    {
        "name": "MQTT_Publisher",
        "script": ROOT / "run_publisher.py",
        "excludes": ["numpy", "scipy", "sklearn", "docx", "lxml", "tkinter", "matplotlib"],
        "hidden": ["uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto", "uvicorn.protocols", "uvicorn.protocols.http", "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto", "uvicorn.lifespan", "uvicorn.lifespan.on", "paho.mqtt.client"],
    },
    {
        "name": "MQTT_Subscriber",
        "script": ROOT / "run_subscriber.py",
        "excludes": ["numpy", "scipy", "sklearn", "docx", "lxml", "tkinter", "matplotlib"],
        "hidden": ["uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto", "uvicorn.protocols", "uvicorn.protocols.http", "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto", "uvicorn.lifespan", "uvicorn.lifespan.on", "paho.mqtt.client"],
    },
    {
        "name": "MQTT_DataAnalysis",
        "script": ROOT / "run_analysis.py",
        "excludes": ["docx", "lxml", "tkinter", "matplotlib"],
        "hidden": [
            "uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto",
            "uvicorn.protocols", "uvicorn.protocols.http", "uvicorn.protocols.http.auto",
            "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto",
            "uvicorn.lifespan", "uvicorn.lifespan.on",
            "paho.mqtt.client",
            "sklearn.ensemble._hist_gradient_boosting.gradient_boosting",
            "sklearn.ensemble._hist_gradient_boosting.histogram",
            "sklearn.ensemble._hist_gradient_boosting.splitting",
            "sklearn.ensemble._hist_gradient_boosting.predictor",
            "sklearn.utils._typedefs",
            "sklearn.utils._heap",
            "sklearn.utils._sorting",
            "sklearn.utils._vector_sentinel",
            "sklearn.neighbors._partition_nodes",
        ],
    },
]


def main():
    env = os.environ.copy()
    env["TEMP"] = str(ROOT / ".cache" / "tmp")
    env["TMP"] = str(ROOT / ".cache" / "tmp")
    env["PYINSTALLER_CONFIG_DIR"] = str(CACHE_DIR / "config")
    for d in [BUILD_DIR, SPEC_DIR, DIST_DIR, Path(env["TEMP"]), Path(env["PYINSTALLER_CONFIG_DIR"])]:
        d.mkdir(parents=True, exist_ok=True)

    static_src = ROOT / "src" / "static"

    for t in TARGETS:
        print(f"\n>>> Building {t['name']} (--onedir, zero C: runtime temp) ...")
        out_sub = DIST_DIR / t["name"]
        if out_sub.exists():
            shutil.rmtree(out_sub)

        cmd = [
            str(VENV_PYINSTALLER),
            "--noconfirm",
            "--clean",
            "--onedir",
            "--name", t["name"],
            "--distpath", str(DIST_DIR),
            "--workpath", str(BUILD_DIR),
            "--specpath", str(SPEC_DIR),
            "--add-data", f"{static_src};static",
            "--paths", str(ROOT),
        ]
        for ex in t["excludes"]:
            cmd += ["--exclude-module", ex]
        for hi in t["hidden"]:
            cmd += ["--hidden-import", hi]
        cmd.append(str(t["script"]))

        subprocess.run(cmd, env=env, check=True)
        print(f"[OK] Built {out_sub / (t['name'] + '.exe')}")

    # Copy shared runtime directories next to the executable folders (parent = dist_release/可执行文件)
    for folder_name in ["data", "broker"]:
        dst = DIST_DIR / folder_name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(ROOT / folder_name, dst)

    (DIST_DIR / "storage").mkdir(parents=True, exist_ok=True)
    # Remove any runtime-only conf
    rt_conf = DIST_DIR / "broker" / "mosquitto" / "mosquitto_runtime.conf"
    if rt_conf.exists():
        rt_conf.unlink()

    print("\n=== ALL 4 STANDALONE EXECUTABLES BUILT SUCCESSFULLY ===")


if __name__ == "__main__":
    main()
