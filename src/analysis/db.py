"""SQLite local storage layer for the Data Processing & Analysis node."""

import csv
import io
import sqlite3
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.common.config import get_storage_dir


class SensorDatabase:
    """Thread-safe SQLite database storing received MQTT sensor telemetry."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else (get_storage_dir() / "iot_sensor.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS sensor_readings (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        station_id TEXT NOT NULL,
                        station_name TEXT NOT NULL,
                        zone TEXT DEFAULT '',
                        lng REAL DEFAULT 0.0,
                        lat REAL DEFAULT 0.0,
                        timestamp TEXT NOT NULL,
                        temperature REAL,
                        humidity REAL,
                        pressure REAL,
                        is_interpolated INTEGER DEFAULT 0,
                        received_at TEXT DEFAULT (datetime('now', 'localtime')),
                        UNIQUE(station_id, timestamp)
                    );
                    CREATE INDEX IF NOT EXISTS idx_readings_station_ts
                        ON sensor_readings(station_id, timestamp);
                    CREATE INDEX IF NOT EXISTS idx_readings_ts
                        ON sensor_readings(timestamp);
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def upsert_reading(self, rec: Dict) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO sensor_readings
                        (station_id, station_name, zone, lng, lat, timestamp, temperature, humidity, pressure, is_interpolated)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(station_id, timestamp) DO UPDATE SET
                        temperature = COALESCE(excluded.temperature, sensor_readings.temperature),
                        humidity = COALESCE(excluded.humidity, sensor_readings.humidity),
                        pressure = COALESCE(excluded.pressure, sensor_readings.pressure),
                        station_name = excluded.station_name,
                        zone = excluded.zone,
                        lng = excluded.lng,
                        lat = excluded.lat,
                        received_at = datetime('now', 'localtime')
                    """,
                    (
                        rec.get("station_id", "ST01"),
                        rec.get("station_name", "嘉定安亭中心站"),
                        rec.get("zone", ""),
                        float(rec.get("lng", 121.1705)),
                        float(rec.get("lat", 31.2892)),
                        rec["timestamp"],
                        rec.get("temperature"),
                        rec.get("humidity"),
                        rec.get("pressure"),
                        1 if rec.get("is_interpolated") else 0,
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def bulk_upsert(self, records: List[Dict]) -> int:
        if not records:
            return 0
        rows = [
            (
                r.get("station_id", "ST01"),
                r.get("station_name", "嘉定安亭中心站"),
                r.get("zone", ""),
                float(r.get("lng", 121.1705)),
                float(r.get("lat", 31.2892)),
                r["timestamp"],
                r.get("temperature"),
                r.get("humidity"),
                r.get("pressure"),
                1 if r.get("is_interpolated") else 0,
            )
            for r in records
        ]
        with self._lock:
            conn = self._connect()
            try:
                conn.executemany(
                    """
                    INSERT INTO sensor_readings
                        (station_id, station_name, zone, lng, lat, timestamp, temperature, humidity, pressure, is_interpolated)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(station_id, timestamp) DO UPDATE SET
                        temperature = COALESCE(excluded.temperature, sensor_readings.temperature),
                        humidity = COALESCE(excluded.humidity, sensor_readings.humidity),
                        pressure = COALESCE(excluded.pressure, sensor_readings.pressure)
                    """,
                    rows,
                )
                conn.commit()
                return len(rows)
            finally:
                conn.close()

    def clear_all(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM sensor_readings")
                conn.commit()
            finally:
                conn.close()

    def get_summary(self) -> Dict:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_rows,
                        COUNT(DISTINCT station_id) AS station_count,
                        MIN(timestamp) AS start_time,
                        MAX(timestamp) AS end_time,
                        AVG(temperature) AS avg_temp,
                        MIN(temperature) AS min_temp,
                        MAX(temperature) AS max_temp,
                        AVG(humidity) AS avg_hum,
                        MIN(humidity) AS min_hum,
                        MAX(humidity) AS max_hum,
                        AVG(pressure) AS avg_pres,
                        MIN(pressure) AS min_pres,
                        MAX(pressure) AS max_pres,
                        SUM(is_interpolated) AS interpolated_rows
                    FROM sensor_readings
                    """
                ).fetchone()

                st_rows = conn.execute(
                    """
                    SELECT
                        station_id, station_name, zone, lng, lat,
                        COUNT(*) AS count,
                        ROUND(AVG(temperature), 2) AS avg_temp,
                        ROUND(MIN(temperature), 2) AS min_temp,
                        ROUND(MAX(temperature), 2) AS max_temp,
                        ROUND(AVG(humidity), 2) AS avg_hum,
                        ROUND(AVG(pressure), 2) AS avg_pres,
                        MAX(timestamp) AS last_ts
                    FROM sensor_readings
                    GROUP BY station_id
                    ORDER BY station_id
                    """
                ).fetchall()

                size_kb = round(self.db_path.stat().st_size / 1024.0, 2) if self.db_path.exists() else 0.0
                return {
                    "db_path": str(self.db_path),
                    "db_size_kb": size_kb,
                    "total_rows": row["total_rows"] or 0,
                    "station_count": row["station_count"] or 0,
                    "start_time": row["start_time"] or "",
                    "end_time": row["end_time"] or "",
                    "interpolated_rows": row["interpolated_rows"] or 0,
                    "temperature": {
                        "avg": round(row["avg_temp"], 2) if row["avg_temp"] is not None else None,
                        "min": round(row["min_temp"], 2) if row["min_temp"] is not None else None,
                        "max": round(row["max_temp"], 2) if row["max_temp"] is not None else None,
                    },
                    "humidity": {
                        "avg": round(row["avg_hum"], 2) if row["avg_hum"] is not None else None,
                        "min": round(row["min_hum"], 2) if row["min_hum"] is not None else None,
                        "max": round(row["max_hum"], 2) if row["max_hum"] is not None else None,
                    },
                    "pressure": {
                        "avg": round(row["avg_pres"], 2) if row["avg_pres"] is not None else None,
                        "min": round(row["min_pres"], 2) if row["min_pres"] is not None else None,
                        "max": round(row["max_pres"], 2) if row["max_pres"] is not None else None,
                    },
                    "stations": [dict(r) for r in st_rows],
                }
            finally:
                conn.close()

    def query_series(
        self,
        station_id: str = "ST01",
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict]:
        clauses = ["station_id = ?"]
        params: List = [station_id]
        if start_time:
            clauses.append("timestamp >= ?")
            params.append(start_time)
        if end_time:
            clauses.append("timestamp <= ?")
            params.append(end_time)

        sql = f"""
            SELECT station_id, station_name, timestamp, temperature, humidity, pressure, is_interpolated
            FROM sensor_readings
            WHERE {' AND '.join(clauses)}
            ORDER BY timestamp ASC
        """
        if limit:
            sql += f" LIMIT {int(limit)}"

        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def export_csv(self, station_id: Optional[str] = None) -> str:
        with self._lock:
            conn = self._connect()
            try:
                if station_id:
                    rows = conn.execute(
                        """
                        SELECT station_id, station_name, zone, lng, lat, timestamp, temperature, humidity, pressure
                        FROM sensor_readings WHERE station_id = ? ORDER BY timestamp ASC
                        """,
                        (station_id,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT station_id, station_name, zone, lng, lat, timestamp, temperature, humidity, pressure
                        FROM sensor_readings ORDER BY station_id, timestamp ASC
                        """
                    ).fetchall()
            finally:
                conn.close()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["station_id", "station_name", "zone", "lng", "lat", "timestamp", "temperature(C)", "humidity(%RH)", "pressure(hPa)"])
        for r in rows:
            writer.writerow([r["station_id"], r["station_name"], r["zone"], r["lng"], r["lat"], r["timestamp"], r["temperature"], r["humidity"], r["pressure"]])
        return buf.getvalue()
