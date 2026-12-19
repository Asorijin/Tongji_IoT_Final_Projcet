"""Entry point for Node 3: MQTT Subscriber Real-Time Monitor GUI (Port 8002)."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.common.server import serve
from src.common.config import DEFAULT_SUBSCRIBER_UI_PORT
from src.subscriber.app import app


def main():
    parser = argparse.ArgumentParser(description="MQTT 实时订阅监控端 (Subscriber)")
    parser.add_argument("--host", default="127.0.0.1", help="Web 界面监听地址")
    parser.add_argument("--port", type=int, default=DEFAULT_SUBSCRIBER_UI_PORT, help="Web 界面端口 (默认 8002)")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    print("=" * 64)
    print("  [节点 3/4] MQTT 实时订阅监控端 (Subscriber)")
    print(f"  界面地址: {url}")
    print("=" * 64)
    serve(app, args.host, args.port, open_url=None if args.no_browser else url)


if __name__ == "__main__":
    main()
