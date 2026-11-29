"""Ghi CSV và khử trùng (device_id, seq) trước khi tính N_received.

Bản tin QoS 1 bị broker gửi lại không tạo dòng thứ hai. ACK vẫn được phát
cho bản hợp lệ đã thấy, để nút biên ghép được gói nếu ACK trước bị mất.
distance_m và run_id lấy từ phiên logger, không từ payload.
"""

from __future__ import annotations

import csv
import os
from collections import deque
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Any

from protocol import safe_run_id, validate_data

LOGGER_FIELDS = (
    "ts_server",
    "device_id",
    "seq",
    "waste_type",
    "bin_status",
    "alarm",
    "rssi",
    "qos",
    "distance_m",
    "run_id",
)


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


class SessionLog:
    def __init__(
        self,
        data_dir: Path,
        run_id: str,
        distance_m: float | None,
        qos: int,
        *,
        device_id: str,
    ) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.device_id = device_id
        self.run_id = safe_run_id(run_id)
        self.distance_m = distance_m
        self.qos = qos
        self.path = self._path_for(self.run_id)
        self.seen: set[tuple[str, int]] = set()
        self.recent: deque[dict[str, Any]] = deque(maxlen=20)
        self.lock = Lock()
        self._load()

    def _path_for(self, run_id: str) -> Path:
        return self.data_dir / f"logger_{run_id}.csv"

    def set_session(self, run_id: str, distance_m: float | None, qos: int) -> None:
        run_id = safe_run_id(run_id)
        with self.lock:
            self.distance_m = distance_m
            self.qos = qos
            if run_id == self.run_id:
                return
            self.run_id = run_id
            self.path = self._path_for(run_id)
            self.seen.clear()
            self.recent.clear()
            self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        with self.path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                try:
                    seq = int(row["seq"])
                except (KeyError, TypeError, ValueError):
                    continue
                device = row.get("device_id") or ""
                self.seen.add((device, seq))
                self.recent.append(_row_public(row))

    def ingest(self, obj: dict[str, Any], message_qos: int) -> str:
        error = validate_data(obj, device_id=self.device_id)
        if error:
            return f"invalid:{error}"
        key = (obj["device_id"], obj["seq"])
        with self.lock:
            if key in self.seen:
                return "duplicate"
            record = {
                "ts_server": datetime.now().isoformat(timespec="milliseconds"),
                "device_id": obj["device_id"],
                "seq": obj["seq"],
                "waste_type": obj["waste_type"],
                "bin_status": obj["bin_status"],
                "alarm": obj["alarm"],
                "rssi": obj["rssi"],
                "qos": message_qos,
                "distance_m": self.distance_m,
                "run_id": self.run_id,
            }
            self._append(record)
            self.seen.add(key)
            self.recent.append(record)
            return "stored"

    def _append(self, record: dict[str, Any]) -> None:
        new_file = not self.path.exists()
        with self.path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=LOGGER_FIELDS)
            if new_file:
                writer.writeheader()
            writer.writerow({key: _cell(record[key]) for key in LOGGER_FIELDS})
            handle.flush()
            os.fsync(handle.fileno())

    def snapshot_events(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = list(self.recent)
        rows.reverse()
        return rows

    def count(self) -> int:
        with self.lock:
            return len(self.seen)

    def session(self) -> dict[str, Any]:
        with self.lock:
            return {
                "run_id": self.run_id,
                "distance_m": self.distance_m,
                "qos": self.qos,
            }


def _row_public(row: dict[str, str]) -> dict[str, Any]:
    alarm = row.get("alarm", "")
    rssi = row.get("rssi", "")
    distance = row.get("distance_m", "")
    return {
        "ts_server": row.get("ts_server", ""),
        "device_id": row.get("device_id", ""),
        "seq": int(row["seq"]),
        "waste_type": row.get("waste_type", ""),
        "bin_status": row.get("bin_status", ""),
        "alarm": alarm == "true",
        "rssi": int(rssi) if rssi not in ("", None) else None,
        "qos": int(row["qos"]) if row.get("qos") else None,
        "distance_m": float(distance) if distance else None,
        "run_id": row.get("run_id", ""),
    }
