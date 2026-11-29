"""Công thức mục 4.1.3: RTT trên đồng hồ nút, packet loss sau khử trùng, SD mẫu.

Mẫu ACK timeout không vào RTT và không cộng vào packet loss chiều đi.
Không điền số liệu mẫu của Bảng 4.3.
"""

from __future__ import annotations

import csv
import math
import statistics
from pathlib import Path
from typing import Any


def packet_loss_pct(n_sent: int, n_received: int) -> float:
    if n_sent <= 0:
        raise ValueError("N_sent phai duong")
    return (n_sent - n_received) / n_sent * 100.0


def rtt_summary(samples_ms: list[float]) -> dict[str, float | int | None]:
    if not samples_ms:
        return {"n": 0, "min": None, "max": None, "mean": None, "sd": None}
    mean = statistics.fmean(samples_ms)
    sd = statistics.stdev(samples_ms) if len(samples_ms) >= 2 else None
    return {
        "n": len(samples_ms),
        "min": min(samples_ms),
        "max": max(samples_ms),
        "mean": mean,
        "sd": sd,
    }


def mean_rssi(values: list[int]) -> float | None:
    if not values:
        return None
    return statistics.fmean(values)


def _num(text: str) -> float | None:
    text = (text or "").strip()
    if text == "":
        return None
    return float(text)


def _int(text: str) -> int | None:
    text = (text or "").strip()
    if text == "":
        return None
    return int(float(text))


def load_edge(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            rows.append(
                {
                    "seq": int(row["seq"]),
                    "rtt_ms": _num(row.get("rtt_ms", "")),
                    "ack_timeout": row.get("ack_timeout", "") in ("1", "true"),
                    "rssi": _int(row.get("rssi", "")),
                    "rssi_valid": row.get("rssi_valid", "1") in ("1", "true"),
                    "qos": _int(row.get("qos", "")),
                    "distance_m": _num(row.get("distance_m", "")),
                    "run_id": row.get("run_id", ""),
                }
            )
    return rows


def load_logger_unique(path: Path) -> list[dict[str, Any]]:
    seen: set[tuple[str, int]] = set()
    rows: list[dict[str, Any]] = []
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = (row.get("device_id", ""), int(row["seq"]))
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "seq": key[1],
                    "device_id": key[0],
                    "qos": _int(row.get("qos", "")),
                    "distance_m": _num(row.get("distance_m", "")),
                    "run_id": row.get("run_id", path.stem.removeprefix("logger_")),
                }
            )
    return rows


def summarise_run(edge_rows: list[dict[str, Any]], logger_rows: list[dict[str, Any]]) -> dict[str, Any]:
    n_sent = len(edge_rows)
    received_seq = {row["seq"] for row in logger_rows}
    n_received = len(received_seq)
    timeouts = [row for row in edge_rows if row["ack_timeout"]]
    rtts = [
        row["rtt_ms"]
        for row in edge_rows
        if not row["ack_timeout"] and row["rtt_ms"] is not None
    ]
    rssi_invalid = any(not row["rssi_valid"] for row in edge_rows)
    rssis = [row["rssi"] for row in edge_rows if row["rssi"] is not None and row["rssi_valid"]]
    distance = next((row["distance_m"] for row in edge_rows if row["distance_m"] is not None), None)
    qos = next((row["qos"] for row in edge_rows if row["qos"] is not None), None)
    run_id = edge_rows[0]["run_id"] if edge_rows else (logger_rows[0]["run_id"] if logger_rows else "")
    loss = packet_loss_pct(n_sent, n_received) if n_sent else None
    return {
        "run_id": run_id,
        "distance_m": distance,
        "qos": qos,
        "n_sent": n_sent,
        "n_received": n_received,
        "packet_loss_pct": loss,
        "rssi_mean": None if rssi_invalid else mean_rssi([v for v in rssis if v is not None]),
        "rssi_valid": not rssi_invalid and bool(rssis),
        "rtt": rtt_summary([v for v in rtts if v is not None]),
        "ack_timeouts": len(timeouts),
    }


def collect(data_dir: Path) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for edge_path in sorted(data_dir.glob("edge_*.csv")):
        run_id = edge_path.stem.removeprefix("edge_")
        logger_path = data_dir / f"logger_{run_id}.csv"
        edge_rows = load_edge(edge_path)
        logger_rows = load_logger_unique(logger_path) if logger_path.exists() else []
        summary = summarise_run(edge_rows, logger_rows)
        summary["logger_missing"] = not logger_path.exists()
        runs.append(summary)
    return runs


def _fmt(value: float | None, digits: int) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    return f"{value:.{digits}f}"


def markdown_table(runs: list[dict[str, Any]]) -> str:
    header = (
        "| Cự ly (m) | QoS | Phiên | Gói gửi | Gói nhận | Packet loss (%) | "
        "RSSI TB (dBm) | RTT min (ms) | RTT max (ms) | RTT TB (ms) | SD (ms) | ACK timeout |"
    )
    sep = "|---|---|---|---|---|---|---|---|---|---|---|---|"
    lines = [
        header,
        sep,
    ]
    if not runs:
        lines.append("| — | — | — | — | — | — | — | — | — | — | — | — |")
    for run in runs:
        rtt = run["rtt"]
        distance = "—" if run["distance_m"] is None else _fmt(float(run["distance_m"]), 0 if float(run["distance_m"]).is_integer() else 1)
        qos = "—" if run["qos"] is None else str(run["qos"])
        rssi = "—" if not run["rssi_valid"] else _fmt(run["rssi_mean"], 1)
        loss = "—" if run["packet_loss_pct"] is None else _fmt(run["packet_loss_pct"], 2)
        lines.append(
            "| {d} | {q} | {rid} | {sent} | {recv} | {loss} | {rssi} | {mn} | {mx} | {mean} | {sd} | {ack} |".format(
                d=distance,
                q=qos,
                rid=run["run_id"] or "—",
                sent=run["n_sent"],
                recv=run["n_received"],
                loss=loss,
                rssi=rssi,
                mn=_fmt(rtt["min"], 2),
                mx=_fmt(rtt["max"], 2),
                mean=_fmt(rtt["mean"], 2),
                sd=_fmt(rtt["sd"], 2),
                ack=run["ack_timeouts"],
            )
        )
    notes = [
        "",
        "Packet loss = (N_sent − N_received) / N_sent × 100, N_received đã khử trùng `(device_id, seq)`.",
        "RTT = t_ack − t_send trên đồng hồ nút biên. Mẫu ACK timeout không vào RTT.",
        "ACK timeout đếm riêng, không cộng vào packet loss chiều đi.",
        "SD là độ lệch chuẩn mẫu (n − 1) trên các RTT hợp lệ. Một mẫu thì SD để trống.",
        "RSSI trung bình bỏ qua cả cột nếu phiên có lần đọc `iw` không trả signal; ô đó là «—».",
        "Bảng chỉ chứa phiên có trong `data/`. Không chép số liệu Bảng 4.3 của báo cáo.",
    ]
    return "\n".join(lines + notes) + "\n"


def render_svg(runs: list[dict[str, Any]]) -> str:
    """RTT trung bình ± SD và RSSI theo cự ly. QoS 0 nét liền, QoS 1 nét đứt."""
    points = [run for run in runs if run["distance_m"] is not None and run["rtt"]["mean"] is not None]
    width, height = 960, 460
    left, right = 64, 880
    panel_top = 36
    panel_h = 150
    gap = 36

    def axis(plot_top: int, values: list[float], invert: bool = False) -> tuple[float, float]:
        if not values:
            return 0.0, 1.0
        lo, hi = min(values), max(values)
        if lo == hi:
            lo -= 1
            hi += 1
        pad = (hi - lo) * 0.15
        return lo - pad, hi + pad

    def y_of(value: float, lo: float, hi: float, top: int, invert: bool = False) -> float:
        span = hi - lo
        frac = (value - lo) / span
        if not invert:
            frac = 1 - frac
        return top + frac * panel_h

    rtt_vals: list[float] = []
    rssi_vals: list[float] = []
    for run in points:
        rtt_vals.append(float(run["rtt"]["mean"]))
        sd = run["rtt"]["sd"] or 0.0
        rtt_vals.append(float(run["rtt"]["mean"]) + sd)
        rtt_vals.append(float(run["rtt"]["mean"]) - sd)
        if run["rssi_valid"] and run["rssi_mean"] is not None:
            rssi_vals.append(float(run["rssi_mean"]))

    distances = sorted({float(run["distance_m"]) for run in points}) or [0.0]

    def x_of(distance: float) -> float:
        if len(distances) == 1:
            return (left + right) / 2
        lo, hi = distances[0], distances[-1]
        return left + (distance - lo) / (hi - lo) * (right - left)

    rtt_lo, rtt_hi = axis(panel_top, rtt_vals)
    rssi_top = panel_top + panel_h + gap
    rssi_lo, rssi_hi = axis(rssi_top, rssi_vals)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#171719"/>',
        '<text x="64" y="22" fill="#ffffff" font-family="Public Sans, sans-serif" font-size="13">RTT trung bình ± SD và RSSI theo cự ly</text>',
        '<text x="64" y="448" fill="#8a8c92" font-family="Public Sans, sans-serif" font-size="12">Nét liền QoS 0. Nét đứt QoS 1. Mẫu ACK timeout không có trên hình.</text>',
    ]

    def frame(top: int, label: str) -> None:
        parts.append(f'<text x="16" y="{top + 12}" fill="#8a8c92" font-family="Public Sans, sans-serif" font-size="12">{label}</text>')
        parts.append(f'<line x1="{left}" y1="{top + panel_h}" x2="{right}" y2="{top + panel_h}" stroke="#2a2a2e" stroke-width="1"/>')
        for distance in distances:
            x = x_of(distance)
            parts.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top + panel_h}" stroke="#222224" stroke-width="1"/>')
            parts.append(
                f'<text x="{x:.1f}" y="{top + panel_h + 16}" fill="#8a8c92" font-family="IBM Plex Mono, monospace" font-size="11" text-anchor="middle">{distance:g} m</text>'
            )

    frame(panel_top, "ms")
    frame(rssi_top, "dBm")

    def series(qos: int, key: str) -> None:
        chosen = [run for run in points if run["qos"] == qos]
        dash = "" if qos == 0 else ' stroke-dasharray="5 4"'
        coords = []
        for run in sorted(chosen, key=lambda item: float(item["distance_m"])):
            if key == "rtt":
                value = run["rtt"]["mean"]
            else:
                if not run["rssi_valid"] or run["rssi_mean"] is None:
                    continue
                value = run["rssi_mean"]
            if value is None:
                continue
            lo, hi, top = (rtt_lo, rtt_hi, panel_top) if key == "rtt" else (rssi_lo, rssi_hi, rssi_top)
            x = x_of(float(run["distance_m"]))
            y = y_of(float(value), lo, hi, top)
            coords.append((x, y, run))
        if len(coords) >= 2:
            path = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in coords)
            parts.append(f'<polyline fill="none" stroke="#f2f2f3" stroke-width="1.5"{dash} points="{path}"/>')
        for x, y, run in coords:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#f2f2f3"/>')
            if key == "rtt" and run["rtt"]["sd"] is not None:
                sd = float(run["rtt"]["sd"])
                y1 = y_of(float(run["rtt"]["mean"]) - sd, rtt_lo, rtt_hi, panel_top)
                y2 = y_of(float(run["rtt"]["mean"]) + sd, rtt_lo, rtt_hi, panel_top)
                parts.append(f'<line x1="{x:.1f}" y1="{y1:.1f}" x2="{x:.1f}" y2="{y2:.1f}" stroke="#f2f2f3" stroke-width="1"/>')

    if points:
        series(0, "rtt")
        series(1, "rtt")
        series(0, "rssi")
        series(1, "rssi")
    else:
        parts.append('<text x="64" y="120" fill="#8a8c92" font-family="Public Sans, sans-serif" font-size="13">Chưa có phiên có cự ly và RTT hợp lệ.</text>')

    parts.append("</svg>")
    return "\n".join(parts) + "\n"
