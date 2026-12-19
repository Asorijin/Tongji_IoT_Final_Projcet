"""NDJSON IoT dataset loader, chronological sorter, missing-value cleaner, and multi-station generator."""

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .config import STATIONS, STATIONS_MAP, get_data_dir


def _parse_ndjson_file(file_path: Path) -> Tuple[Dict[str, Optional[float]], int, int]:
    """
    Parse a multi-line JSON file where each line is a JSON object mapping ISO timestamp -> string value.
    Returns (timestamp_to_float_or_None, total_raw_entries, missing_count).
    """
    records: Dict[str, Optional[float]] = {}
    total_raw = 0
    missing = 0

    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            for ts, raw_val in obj.items():
                total_raw += 1
                if raw_val is None or str(raw_val).strip() == "":
                    records[ts] = None
                    missing += 1
                else:
                    try:
                        records[ts] = float(raw_val)
                    except ValueError:
                        records[ts] = None
                        missing += 1

    return records, total_raw, missing


def _linear_interpolate(values: List[Optional[float]]) -> List[Optional[float]]:
    """Fill missing None values via linear interpolation (with edge forward/backward fill)."""
    n = len(values)
    result = list(values)
    valid_indices = [i for i, v in enumerate(result) if v is not None]
    if not valid_indices:
        return result

    # Fill leading gaps
    first_idx = valid_indices[0]
    for i in range(0, first_idx):
        result[i] = result[first_idx]

    # Fill trailing gaps
    last_idx = valid_indices[-1]
    for i in range(last_idx + 1, n):
        result[i] = result[last_idx]

    # Linearly interpolate interior gaps
    for k in range(len(valid_indices) - 1):
        i0 = valid_indices[k]
        i1 = valid_indices[k + 1]
        if i1 - i0 > 1:
            v0 = result[i0]
            v1 = result[i1]
            span = i1 - i0
            for j in range(i0 + 1, i1):
                ratio = (j - i0) / span
                result[j] = round(v0 + (v1 - v0) * ratio, 2)

    return result


class IoTDataset:
    """In-memory cleaned and sorted regional temperature/humidity/pressure dataset."""

    def __init__(self, data_dir: Optional[Path] = None, clean_mode: str = "interpolate"):
        self.data_dir = Path(data_dir) if data_dir else get_data_dir()
        self.clean_mode = clean_mode  # 'interpolate' | 'drop'
        self.records: List[Dict] = []
        self.stats: Dict = {}
        self.load(clean_mode=clean_mode)

    def load(self, clean_mode: Optional[str] = None) -> Dict:
        if clean_mode:
            self.clean_mode = clean_mode

        t_path = self.data_dir / "temperature.txt"
        h_path = self.data_dir / "humidity.txt"
        p_path = self.data_dir / "pressure.txt"

        if not (t_path.exists() and h_path.exists() and p_path.exists()):
            raise FileNotFoundError(
                f"在目录 {self.data_dir} 下未找到完整数据文件 (temperature.txt, humidity.txt, pressure.txt)"
            )

        t_map, t_raw, t_miss = _parse_ndjson_file(t_path)
        h_map, h_raw, h_miss = _parse_ndjson_file(h_path)
        p_map, p_raw, p_miss = _parse_ndjson_file(p_path)

        all_ts = sorted(set(t_map.keys()) | set(h_map.keys()) | set(p_map.keys()))

        t_list = [t_map.get(ts) for ts in all_ts]
        h_list = [h_map.get(ts) for ts in all_ts]
        p_list = [p_map.get(ts) for ts in all_ts]

        if self.clean_mode == "interpolate":
            t_clean = _linear_interpolate(t_list)
            h_clean = _linear_interpolate(h_list)
            p_clean = _linear_interpolate(p_list)
            rows = []
            for idx, ts in enumerate(all_ts):
                if t_clean[idx] is not None and h_clean[idx] is not None and p_clean[idx] is not None:
                    rows.append({
                        "index": len(rows),
                        "timestamp": ts,
                        "temperature": round(float(t_clean[idx]), 2),
                        "humidity": round(float(h_clean[idx]), 2),
                        "pressure": round(float(p_clean[idx]), 2),
                        "is_interpolated": (t_list[idx] is None or h_list[idx] is None or p_list[idx] is None),
                    })
        else:
            rows = []
            for idx, ts in enumerate(all_ts):
                if t_list[idx] is not None and h_list[idx] is not None and p_list[idx] is not None:
                    rows.append({
                        "index": len(rows),
                        "timestamp": ts,
                        "temperature": round(float(t_list[idx]), 2),
                        "humidity": round(float(h_list[idx]), 2),
                        "pressure": round(float(p_list[idx]), 2),
                        "is_interpolated": False,
                    })

        self.records = rows
        temps = [r["temperature"] for r in rows]
        hums = [r["humidity"] for r in rows]
        press = [r["pressure"] for r in rows]

        self.stats = {
            "data_dir": str(self.data_dir),
            "clean_mode": self.clean_mode,
            "total_timestamps": len(all_ts),
            "valid_records": len(rows),
            "start_time": rows[0]["timestamp"] if rows else "",
            "end_time": rows[-1]["timestamp"] if rows else "",
            "missing": {
                "temperature": t_miss,
                "humidity": h_miss,
                "pressure": p_miss,
                "total": t_miss + h_miss + p_miss,
            },
            "raw_counts": {
                "temperature": t_raw,
                "humidity": h_raw,
                "pressure": p_raw,
            },
            "ranges": {
                "temperature": [min(temps), max(temps)] if temps else [0, 0],
                "humidity": [min(hums), max(hums)] if hums else [0, 0],
                "pressure": [min(press), max(press)] if press else [0, 0],
            },
        }
        return self.stats

    def get_station_reading(self, row: Dict, station_id: str) -> Dict:
        """Build a physically consistent reading for a given monitoring station."""
        st = STATIONS_MAP.get(station_id, STATIONS[0])
        idx = row.get("index", 0)
        # Small smooth deterministic micro-variation for non-reference stations
        phase = 0.0 if station_id == "ST01" else math.sin(idx * 0.07 + int(st["station_id"][2:]) * 1.7) * 0.15

        temp = round(row["temperature"] + st["temp_offset"] + phase, 2)
        hum = round(min(100.0, max(5.0, row["humidity"] + st["hum_offset"] - phase * 1.2)), 2)
        pres = round(row["pressure"] + st["pres_offset"] + phase * 0.2, 2)

        return {
            "station_id": st["station_id"],
            "station_name": st["name"],
            "zone": st["zone"],
            "lng": st["lng"],
            "lat": st["lat"],
            "altitude_m": st["altitude_m"],
            "timestamp": row["timestamp"],
            "temperature": temp,
            "humidity": hum,
            "pressure": pres,
            "units": {"temperature": "℃", "humidity": "%RH", "pressure": "hPa"},
            "is_interpolated": row.get("is_interpolated", False),
        }
