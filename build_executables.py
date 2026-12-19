"""Build all 4 standalone Windows executables."""

import os
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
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


def launchers():
    header = ['@echo off', 'setlocal', 'cd /d "%~dp0"', 'set "DASH_MODE="',
              'if "%~1"=="" set "DASH_MODE=--no-browser"']
    all_nodes = header + ['set "MODE="', 'if "%~1"=="--no-browser" set "MODE=/B"']
    for number, target in enumerate(TARGETS, 1):
        name = target["name"]
        exe = f'"%~dp0{name}\\{name}.exe" %DASH_MODE% %*'
        filename = next(ROOT.glob(f"{number}_*.bat")).name
        single = header + [
            f'if "%~1"=="" start "" /B "%ComSpec%" /D /C open_dashboards.cmd {7999 + number}',
            exe, "if errorlevel 1 pause",
        ]
        (DIST_DIR / filename).write_text("\n".join(single) + "\n", encoding="ascii")
        all_nodes.append(f'start "{name}" %MODE% /D "%~dp0{name}" {exe}')
    all_nodes.append('if "%~1"=="" call open_dashboards.cmd')
    (DIST_DIR / next(ROOT.glob("0_*.bat")).name).write_text("\n".join(all_nodes) + "\n", encoding="ascii")
    for filename in ("停止全部演示进程.bat", "open_dashboards.cmd"):
        shutil.copy2(ROOT / filename, DIST_DIR)


def main():
    env = os.environ.copy()
    env["TEMP"] = str(ROOT / ".cache" / "tmp")
    env["TMP"] = str(ROOT / ".cache" / "tmp")
    env["PYINSTALLER_CONFIG_DIR"] = str(CACHE_DIR / "config")
    for d in [BUILD_DIR, SPEC_DIR, DIST_DIR, Path(env["TEMP"]), Path(env["PYINSTALLER_CONFIG_DIR"])]:
        d.mkdir(parents=True, exist_ok=True)

    static_src = ROOT / "src" / "static"

    for t in TARGETS:
        print(f"\n>>> Building {t['name']} (--onedir) ...")
        out_sub = DIST_DIR / t["name"]
        if out_sub.exists():
            shutil.rmtree(out_sub)

        cmd = [
            str(VENV_PYTHON if VENV_PYTHON.exists() else sys.executable), "-m", "PyInstaller",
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
            # Older sklearn releases shipped this extension separately.
            if hi == "sklearn.utils._heap" and importlib.util.find_spec(hi) is None:
                continue
            cmd += ["--hidden-import", hi]
        cmd.append(str(t["script"]))

        subprocess.run(cmd, env=env, check=True)
        print(f"[OK] Built {out_sub / (t['name'] + '.exe')}")

    # Copy shared runtime directories next to the executable folders (parent = dist_release/可执行文件)
    for folder_name in ["data", "broker"]:
        dst = DIST_DIR / folder_name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(ROOT / folder_name, dst, ignore=shutil.ignore_patterns("mosquitto_runtime*.conf"))

    (DIST_DIR / "storage").mkdir(parents=True, exist_ok=True)
    launchers()

    print("\n=== ALL 4 STANDALONE EXECUTABLES BUILT SUCCESSFULLY ===")


if __name__ == "__main__":
    main()
