"""Entry point for Node 4: Data Processing, Storage & Analysis/Forecasting GUI (Port 8003)."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn
from src.analysis.app import app
from src.common.config import DEFAULT_ANALYSIS_UI_PORT
from src.common.net_utils import open_browser_later


def main():
    parser = argparse.ArgumentParser(description="物联网数据处理、存储与分析预测端")
    parser.add_argument("--host", default="0.0.0.0", help="Web 界面监听地址")
    parser.add_argument("--port", type=int, default=DEFAULT_ANALYSIS_UI_PORT, help="Web 界面端口 (默认 8003)")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    print("=" * 64)
    print("  [节点 4/4] 物联网数据处理、存储与分析预测端")
    print(f"  界面地址: {url}")
    print("=" * 64)
    if not args.no_browser:
        open_browser_later(url, delay=1.2)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
