"""Hợp đồng bản tin smartbin, đúng schema mục 3.2.3 của báo cáo."""

from __future__ import annotations

import json
import re
from typing import Any

DEVICE_ID = "BIN_01"
TOPIC_DEVICE = "BIN01"
DATA_TOPIC = f"smartbin/{TOPIC_DEVICE}/data"
ACK_TOPIC = f"smartbin/{TOPIC_DEVICE}/ack"
# Kênh giám sát cho dashboard. Không nằm trong schema đo và không vào CSV.
STATUS_TOPIC = f"smartbin/{TOPIC_DEVICE}/status"

WASTE_TYPES = ("huu_co", "tai_che", "khac")
BIN_STATUSES = ("available", "full")
COMMANDS = ("huu_co", "tai_che", "khac", "alarm", "full", "available")

WASTE_NAME = {"huu_co": "Hữu cơ", "tai_che": "Tái chế", "khac": "Khác"}
BIN_NAME = {"huu_co": "Xanh", "tai_che": "Vàng", "khac": "Đỏ"}
LCD_WASTE = {"huu_co": "HUU CO", "tai_che": "TAI CHE", "khac": "KHAC"}
LCD_BIN = {"huu_co": "THUNG XANH", "tai_che": "THUNG VANG", "khac": "THUNG DO"}

DATA_KEYS = ("device_id", "seq", "waste_type", "bin_status", "alarm", "rssi")
ACK_KEYS = ("device_id", "seq")

_RUN_ID = re.compile(r"[^A-Za-z0-9_-]")


def lcd(text: str) -> str:
    """Một hàng LCD 16×2: cắt và đệm đúng 16 ký tự."""
    return text[:16].ljust(16)


def safe_run_id(run_id: str) -> str:
    cleaned = _RUN_ID.sub("_", (run_id or "").strip())
    if not cleaned:
        raise ValueError("run_id rỗng")
    return cleaned


def dumps(obj: dict[str, Any]) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def data_payload(
    *,
    device_id: str,
    seq: int,
    waste_type: str,
    bin_status: str,
    alarm: bool,
    rssi: int | None,
) -> str:
    body = {
        "device_id": device_id,
        "seq": seq,
        "waste_type": waste_type,
        "bin_status": bin_status,
        "alarm": alarm,
        "rssi": rssi,
    }
    return dumps(body)


def ack_payload(*, device_id: str, seq: int) -> str:
    return dumps({"device_id": device_id, "seq": seq})


def parse_json(raw: bytes | str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        obj = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, "json"
    if not isinstance(obj, dict):
        return None, "json"
    return obj, None


def _bad_int(value: Any) -> bool:
    return type(value) is not int or value < 1


def validate_data(obj: dict[str, Any], *, device_id: str = DEVICE_ID) -> str | None:
    for key in DATA_KEYS:
        if key not in obj:
            return f"thieu {key}"
    if obj["device_id"] != device_id or not isinstance(obj["device_id"], str):
        return "device_id"
    if _bad_int(obj["seq"]):
        return "seq"
    if obj["waste_type"] not in WASTE_TYPES:
        return "waste_type"
    if obj["bin_status"] not in BIN_STATUSES:
        return "bin_status"
    if type(obj["alarm"]) is not bool:
        return "alarm"
    rssi = obj["rssi"]
    if rssi is not None and type(rssi) is not int:
        return "rssi"
    return None


def validate_ack(obj: dict[str, Any], *, device_id: str = DEVICE_ID) -> str | None:
    for key in ACK_KEYS:
        if key not in obj:
            return f"thieu {key}"
    if obj["device_id"] != device_id or not isinstance(obj["device_id"], str):
        return "device_id"
    if _bad_int(obj["seq"]):
        return "seq"
    return None
