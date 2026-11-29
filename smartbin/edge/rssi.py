"""RSSI tại thời điểm publish, đọc từ `iw dev <iface> link`."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass

_SIGNAL = re.compile(r"signal:\s*(-?\d+)\s*dBm")


@dataclass(frozen=True)
class LinkReading:
    """wifi_up None nghĩa là không đọc được liên kết; không chặn MQTT vì lệnh iw."""

    wifi_up: bool | None
    rssi: int | None
    rssi_valid: bool


def read_link(iface: str = "wlo1") -> LinkReading:
    try:
        out = subprocess.run(
            ["iw", "dev", iface, "link"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return LinkReading(None, None, False)
    if out.returncode != 0:
        return LinkReading(None, None, False)
    text = out.stdout or ""
    if "Not connected" in text:
        return LinkReading(False, None, False)
    match = _SIGNAL.search(text)
    if match:
        return LinkReading(True, int(match.group(1)), True)
    if "Connected to" in text:
        return LinkReading(True, None, False)
    return LinkReading(False, None, False)
