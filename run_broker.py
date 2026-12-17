"""Entry point for Node 1: MQTT Broker Control Panel (Port 8000, MQTT Port 1883)."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn
from src.broker.app import app
from src.common.config import DEFAULT_BROKER_UI_PORT
from src.common.net_utils import open_browser_later


def main():
    parser = argparse.ArgumentParser(description="MQTT Broker 控制中心")
    parser.add_argument("--host", default="0.0.0.0", help="Web 控制台监听地址")
    parser.add_argument("--port", type=int, default=DEFAULT_BROKER_UI_PORT, help="Web 控制台端口 (默认 8000)")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    print("=" * 64)
    print("  [节点 1/4] MQTT Broker 代理与控制中心")
    print(f"  控制台地址: {url}")
    print("=" * 64)
    if not args.no_browser:
        open_browser_later(url, delay=1.2)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
