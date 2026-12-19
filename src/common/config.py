"""Shared configuration, paths, MQTT topic conventions, and simulated regional sensor stations."""

import os
import sys
from pathlib import Path

# Default ports
DEFAULT_MQTT_PORT = int(os.getenv("IOT_MQTT_PORT", "1883"))
DEFAULT_BROKER_UI_PORT = 8000
DEFAULT_PUBLISHER_UI_PORT = 8001
DEFAULT_SUBSCRIBER_UI_PORT = 8002
DEFAULT_ANALYSIS_UI_PORT = 8003

# Topic hierarchy (MQTT 3.1.1 compliant)
TOPIC_PREFIX = "iot/region"


def get_base_dir() -> Path:
    """Return runtime base directory (compatible with both source execution and PyInstaller bundles)."""
    if getattr(sys, "frozen", False):
        # Executable directory for external mutable resources (data/, storage/, broker/)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def get_resource_dir() -> Path:
    """Return directory containing bundled read-only static assets."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)
        if (meipass / "static").exists():
            return meipass
        if (meipass / "src" / "static").exists():
            return meipass / "src"
    return Path(__file__).resolve().parents[1]


def get_static_dir() -> Path:
    res = get_resource_dir()
    if (res / "static").exists():
        return res / "static"
    return get_base_dir() / "src" / "static"


def get_data_dir() -> Path:
    base = get_base_dir()
    for candidate in [
        base / "data",
        base.parent / "data",
        Path(__file__).resolve().parents[2] / "data",
    ]:
        if candidate.exists() and (candidate / "temperature.txt").exists():
            return candidate
    d = base / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_storage_dir() -> Path:
    base = get_base_dir()
    if os.getenv("IOT_STORAGE_DIR"):
        return Path(os.environ["IOT_STORAGE_DIR"])
    if getattr(sys, "frozen", False) and (base.parent / "storage").exists():
        return base.parent / "storage"
    d = base / "storage"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_broker_dir() -> Path:
    base = get_base_dir()
    for candidate in [
        base / "broker" / "mosquitto",
        base.parent / "broker" / "mosquitto",
        Path(__file__).resolve().parents[2] / "broker" / "mosquitto",
    ]:
        if candidate.exists():
            return candidate
    d = base / "broker" / "mosquitto"
    d.mkdir(parents=True, exist_ok=True)
    return d


# Simulated regional monitoring stations around Jiading / Shanghai area
# Offsets are small, physically realistic micro-climate variations around the real dataset values.
STATIONS = [
    {
        "station_id": "ST01",
        "name": "嘉定安亭中心站",
        "zone": "核心监测区",
        "lng": 121.1705,
        "lat": 31.2892,
        "altitude_m": 6.5,
        "temp_offset": 0.0,
        "hum_offset": 0.0,
        "pres_offset": 0.0,
        "description": "基准气象站（完全对应原始传感器观测数据）",
    },
    {
        "station_id": "ST02",
        "name": "同济嘉定校区站",
        "zone": "科教园区",
        "lng": 121.2152,
        "lat": 31.2858,
        "altitude_m": 7.2,
        "temp_offset": -0.35,
        "hum_offset": 1.8,
        "pres_offset": -0.2,
        "description": "校园绿地微气候观测点，湿度略高、气温略低",
    },
    {
        "station_id": "ST03",
        "name": "嘉定新城气象站",
        "zone": "城市建成区",
        "lng": 121.2580,
        "lat": 31.3450,
        "altitude_m": 5.8,
        "temp_offset": 0.65,
        "hum_offset": -2.4,
        "pres_offset": 0.3,
        "description": "城市热岛效应观测点，气温略高、相对湿度偏低",
    },
    {
        "station_id": "ST04",
        "name": "南翔生态湿地站",
        "zone": "生态湿地",
        "lng": 121.3095,
        "lat": 31.2925,
        "altitude_m": 4.2,
        "temp_offset": -0.55,
        "hum_offset": 3.5,
        "pres_offset": 0.5,
        "description": "水体近岸生态站，空气湿润且昼夜温差较小",
    },
    {
        "station_id": "ST05",
        "name": "马陆农科观测站",
        "zone": "农田示范区",
        "lng": 121.2720,
        "lat": 31.3685,
        "altitude_m": 8.0,
        "temp_offset": 0.25,
        "hum_offset": 1.1,
        "pres_offset": -0.4,
        "description": "设施农业环境监测点，光照充足、气压随海拔略降",
    },
]

STATIONS_MAP = {s["station_id"]: s for s in STATIONS}

UNITS = {
    "temperature": "℃",
    "humidity": "%RH",
    "pressure": "hPa",
}
