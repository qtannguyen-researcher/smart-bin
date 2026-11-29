"""Nút biên: quyết định cục bộ trước, MQTT và RTT chạy sau, không chặn LCD."""

from __future__ import annotations

import csv
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt

from edge.logic import LocalDecision, LocalNode
from edge.rssi import read_link
from protocol import (
    ACK_TOPIC,
    DATA_TOPIC,
    DEVICE_ID,
    STATUS_TOPIC,
    WASTE_TYPES,
    ack_payload,
    data_payload,
    parse_json,
    safe_run_id,
    validate_ack,
)

EDGE_FIELDS = (
    "seq",
    "t_send",
    "t_ack",
    "rtt_ms",
    "ack_timeout",
    "rssi",
    "link",
    "waste_type",
    "bin_status",
    "alarm",
    "qos",
    "distance_m",
    "run_id",
    "rssi_valid",
)


def _failed(reason_code: Any) -> bool:
    if hasattr(reason_code, "is_failure"):
        return bool(reason_code.is_failure)
    try:
        return int(reason_code) != 0
    except (TypeError, ValueError):
        return True


def _post_json(url: str, obj: dict[str, Any], timeout: float = 0.4) -> None:
    data = json.dumps(obj).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        response.read()


class EdgeNode:
    def __init__(
        self,
        *,
        broker: str,
        port: int,
        qos: int,
        run_id: str,
        distance_m: float | None,
        ack_timeout_ms: int,
        debounce_ms: int,
        iface: str,
        data_dir: Path,
        http_port: int,
        logger_url: str,
        device_id: str = DEVICE_ID,
        camera_stream: str = "http://192.168.1.7:81/stream",
    ) -> None:
        if qos not in (0, 1):
            raise ValueError("QoS phien chi 0 hoac 1")
        self.broker = broker
        self.port = port
        self.qos = qos
        self.run_id = safe_run_id(run_id)
        self.distance_m = distance_m
        self.ack_timeout_s = ack_timeout_ms / 1000.0
        self.debounce_s = debounce_ms / 1000.0
        self.iface = iface
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.http_port = http_port
        self.logger_url = logger_url.rstrip("/")
        self.device_id = device_id
        self.camera_stream = camera_stream

        self.local = LocalNode()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.mqtt_connected = False
        self.wifi_up: bool | None = None
        self.seq = 0
        self.sent = 0
        self.ack_timeouts = 0
        self.last_rssi: int | None = None
        self.last_rtt_ms: float | None = None
        self.last_ack_timeout = False
        self.rssi_session_valid = True
        self.measuring = False
        self.pending: dict[int, dict[str, Any]] = {}
        self.rows: list[dict[str, Any]] = []
        self.link_was_up: bool | None = None

        self.net_q: queue.Queue[LocalDecision | None] = queue.Queue()
        self.report_q: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self.csv_path = self.data_dir / f"edge_{self.run_id}.csv"
        self.journal_path = self.data_dir / f"outage_{self.run_id}.jsonl"

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"smartbin-edge-{device_id}",
            protocol=mqtt.MQTTv311,
        )
        self.client.reconnect_delay_set(min_delay=5, max_delay=5)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.httpd: ThreadingHTTPServer | None = None
        self.threads: list[threading.Thread] = []

    def start(self) -> None:
        self._journal("process_start", seq=self.seq)
        self.client.connect_async(self.broker, self.port, keepalive=30)
        self.client.loop_start()
        self.threads = [
            threading.Thread(target=self._net_loop, name="edge-net", daemon=True),
            threading.Thread(target=self._timeout_loop, name="edge-timeout", daemon=True),
            threading.Thread(target=self._wifi_loop, name="edge-wifi", daemon=True),
            threading.Thread(target=self._report_loop, name="edge-report", daemon=True),
            threading.Thread(target=self._http_loop, name="edge-http", daemon=True),
        ]
        for thread in self.threads:
            thread.start()
        self._schedule_report()

    def close(self) -> None:
        self._drain_net(3.0)
        self.stop.set()
        self.net_q.put(None)
        self.report_q.put(None)
        try:
            self.client.disconnect()
        except Exception:
            pass
        self.client.loop_stop()
        if self.httpd is not None:
            self.httpd.shutdown()
        self._flush_csv()

    def wait_connected(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.lock:
                if self.mqtt_connected and self.wifi_up is not False:
                    return True
            if self.stop.wait(0.1):
                return False
        return False

    def wait_pending(self, timeout: float) -> None:
        self._drain_net(timeout)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.lock:
                if not self.pending and self.net_q.unfinished_tasks == 0:
                    return
            self.stop.wait(0.05)

    def handle_command(
        self,
        command: str,
        *,
        from_measure: bool = False,
        alarm: bool | None = None,
    ) -> dict[str, Any]:
        now = time.monotonic()
        with self.lock:
            if self.measuring and not from_measure:
                line1, line2 = self.local.lines()
                return self._public_decision(
                    LocalDecision(False, "measuring", False, self.local.waste_type,
                                  self.local.bin_status, self.local.alarm, self.local.buzzer,
                                  line1, line2)
                )
            before_link = self._link_up_locked()
            decision = self.local.decide(command, now, self.debounce_s, alarm=alarm)
            if decision.accepted and not before_link:
                self._journal(
                    "local_classify",
                    waste_type=decision.waste_type,
                    alarm=decision.alarm,
                    seq=self.seq,
                )
        if decision.publish:
            self.net_q.put(decision)
        elif decision.accepted and not decision.publish:
            self._log(f"cuc bo {command}; chua co loai rac de phat MQTT")
        self._schedule_report()
        return self._public_decision(decision)

    def run_measure(self, count: int, interval: float, waste: str) -> None:
        if waste != "rotate" and waste not in WASTE_TYPES:
            raise ValueError("waste phai la rotate, huu_co, tai_che hoac khac")
        self._announce_session()
        with self.lock:
            self.measuring = True
            self.seq = 0
        self._log(f"do {count} ban tin, chu ky {interval}s, qos {self.qos}, waste {waste}")
        try:
            for index in range(count):
                if self.stop.is_set():
                    break
                started = time.monotonic()
                command = WASTE_TYPES[index % 3] if waste == "rotate" else waste
                self.handle_command(command, from_measure=True)
                remaining = interval - (time.monotonic() - started)
                if index != count - 1 and remaining > 0 and self.stop.wait(remaining):
                    break
        finally:
            with self.lock:
                self.measuring = False
            self._schedule_report()

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            line1, line2 = self.local.lines()
            return {
                "device_id": self.device_id,
                "lcd1": line1,
                "lcd2": line2,
                "buzzer": self.local.buzzer,
                "waste_type": self.local.waste_type,
                "bin_status": self.local.bin_status,
                "alarm": self.local.alarm,
                "unknown": self.local.unknown,
                "link": "up" if self._link_up_locked() else "down",
                "mqtt_connected": self.mqtt_connected,
                "wifi_up": self.wifi_up,
                "seq": self.seq,
                "rssi": self.last_rssi,
                "last_rtt_ms": self.last_rtt_ms,
                "last_ack_timeout": self.last_ack_timeout,
                "run_id": self.run_id,
                "distance_m": self.distance_m,
                "qos": self.qos,
                "sent": self.sent,
                "ack_timeouts": self.ack_timeouts,
                "rssi_session_valid": self.rssi_session_valid,
                "measuring": self.measuring,
                "broker": self.broker,
                "camera_stream": self.camera_stream,
            }

    def _link_up_locked(self) -> bool:
        return self.mqtt_connected and self.wifi_up is not False

    def _public_decision(self, decision: LocalDecision) -> dict[str, Any]:
        return {
            "accepted": decision.accepted,
            "reason": decision.reason,
            "publish": decision.publish,
            "waste_type": decision.waste_type,
            "bin_status": decision.bin_status,
            "alarm": decision.alarm,
            "buzzer": decision.buzzer,
            "lcd1": decision.lcd1,
            "lcd2": decision.lcd2,
            "seq": self.seq,
        }

    def _on_connect(self, client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any) -> None:
        if _failed(reason_code):
            self._log(f"MQTT tu choi {reason_code}")
            return
        client.subscribe(ACK_TOPIC, qos=1)
        with self.lock:
            self.mqtt_connected = True
            self.local.set_link(self.wifi_up is not False)
            self._note_link_locked()
        self._log(f"MQTT noi {self.broker}:{self.port}")
        self._schedule_report()

    def _on_disconnect(self, client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any) -> None:
        with self.lock:
            self.mqtt_connected = False
            self.local.set_link(False)
            self._note_link_locked()
        self._log("MQTT mat; thu lai moi 5 giay")
        self._schedule_report()

    def _on_message(self, client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        if message.topic != ACK_TOPIC:
            return
        obj, error = parse_json(message.payload)
        if error or obj is None:
            return
        if validate_ack(obj, device_id=self.device_id):
            return
        seq = obj["seq"]
        now_mono = time.monotonic()
        now_wall = time.time()
        with self.lock:
            pending = self.pending.get(seq)
            if pending is None or pending.get("done"):
                return
            if pending["ack_timeout"]:
                pending["done"] = True
                pending["t_ack"] = now_wall
                self.pending.pop(seq, None)
                self._flush_csv()
                return
            rtt_ms = (now_mono - pending["t_send_mono"]) * 1000.0
            pending["t_ack"] = now_wall
            pending["rtt_ms"] = round(rtt_ms, 3)
            pending["ack_timeout"] = False
            pending["done"] = True
            self.last_rtt_ms = pending["rtt_ms"]
            self.last_ack_timeout = False
            self.pending.pop(seq, None)
            self._flush_csv()
        self._schedule_report()

    def _drain_net(self, timeout: float) -> None:
        """Chờ các quyết định đã xếp hàng được publish trước khi cắt MQTT."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and self.net_q.unfinished_tasks:
            time.sleep(0.01)

    def _net_loop(self) -> None:
        while not self.stop.is_set():
            decision = self.net_q.get()
            try:
                if decision is None:
                    return
                self._publish(decision)
            finally:
                self.net_q.task_done()

    def _publish(self, decision: LocalDecision) -> None:
        reading = read_link(self.iface)
        with self.lock:
            self.wifi_up = reading.wifi_up
            link_up = self.mqtt_connected and reading.wifi_up is not False
            self.local.set_link(link_up)
            self._note_link_locked()
            if not link_up:
                self._log("bo qua publish; lien ket down")
                self._journal("publish_skipped", waste_type=decision.waste_type, seq=self.seq)
                return
            self.seq += 1
            seq = self.seq
            rssi = reading.rssi
            if not reading.rssi_valid:
                self.rssi_session_valid = False
            row = {
                "seq": seq,
                "t_send": None,
                "t_ack": None,
                "rtt_ms": None,
                "ack_timeout": False,
                "rssi": rssi,
                "link": "up",
                "waste_type": decision.waste_type,
                "bin_status": decision.bin_status,
                "alarm": decision.alarm,
                "qos": self.qos,
                "distance_m": self.distance_m,
                "run_id": self.run_id,
                "rssi_valid": reading.rssi_valid,
                "t_send_mono": None,
                "done": False,
            }
            self.pending[seq] = row
            self.rows.append(row)
            self.sent += 1
            self.last_rssi = rssi
            payload = data_payload(
                device_id=self.device_id,
                seq=seq,
                waste_type=decision.waste_type or "khac",
                bin_status=decision.bin_status,
                alarm=decision.alarm,
                rssi=rssi,
            )
            t_mono = time.monotonic()
            row["t_send"] = time.time()
            row["t_send_mono"] = t_mono
            self._flush_csv()
        self.client.publish(DATA_TOPIC, payload, qos=self.qos)
        self._schedule_report()

    def _timeout_loop(self) -> None:
        while not self.stop.wait(0.05):
            now = time.monotonic()
            fired = False
            with self.lock:
                for seq, row in list(self.pending.items()):
                    if row.get("done") or row.get("t_send_mono") is None:
                        continue
                    if now - row["t_send_mono"] < self.ack_timeout_s:
                        continue
                    row["ack_timeout"] = True
                    row["done"] = True
                    self.pending.pop(seq, None)
                    self.ack_timeouts += 1
                    self.last_ack_timeout = True
                    self.last_rtt_ms = None
                    fired = True
                if fired:
                    self._flush_csv()
            if fired:
                self._schedule_report()

    def _wifi_loop(self) -> None:
        while not self.stop.wait(1.0):
            reading = read_link(self.iface)
            with self.lock:
                self.wifi_up = reading.wifi_up
                self.local.set_link(self.mqtt_connected and reading.wifi_up is not False)
                self._note_link_locked()
            self._schedule_report()

    def _note_link_locked(self) -> None:
        up = self._link_up_locked()
        if self.link_was_up is None:
            self.link_was_up = up
            return
        if self.link_was_up and not up:
            self._journal("link_down", seq=self.seq)
        elif not self.link_was_up and up:
            self._journal("link_up", seq=self.seq)
        self.link_was_up = up

    def _report_loop(self) -> None:
        while not self.stop.is_set():
            item = self.report_q.get()
            if item is None:
                return
            latest = item
            while True:
                try:
                    nxt = self.report_q.get_nowait()
                except queue.Empty:
                    break
                if nxt is None:
                    return
                latest = nxt
            self._emit_status(latest)

    def _schedule_report(self) -> None:
        try:
            self.report_q.put_nowait(self.snapshot())
        except Exception:
            pass

    def _emit_status(self, snap: dict[str, Any]) -> None:
        if self.mqtt_connected:
            try:
                self.client.publish(STATUS_TOPIC, json.dumps(snap, ensure_ascii=False), qos=0)
            except Exception:
                pass
        try:
            _post_json(f"{self.logger_url}/api/edge-state", snap)
        except (urllib.error.URLError, TimeoutError, OSError):
            pass

    def _announce_session(self) -> None:
        body = {"run_id": self.run_id, "distance_m": self.distance_m, "qos": self.qos}
        try:
            _post_json(f"{self.logger_url}/api/session", body, timeout=1.0)
            self._log(f"logger nhan phien {self.run_id}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self._log(f"khong bao phien cho logger: {exc}")

    def _flush_csv(self) -> None:
        tmp = self.csv_path.with_suffix(".csv.tmp")
        with tmp.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=EDGE_FIELDS)
            writer.writeheader()
            for row in self.rows:
                writer.writerow({key: _cell(row.get(key)) for key in EDGE_FIELDS})
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(self.csv_path)

    def _journal(self, event: str, **extra: Any) -> None:
        record = {
            "ts": datetime.now().isoformat(timespec="milliseconds"),
            "event": event,
            "run_id": self.run_id,
            **extra,
        }
        with self.journal_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()

    def _log(self, text: str) -> None:
        stamp = datetime.now().isoformat(timespec="milliseconds")
        print(f"[edge {stamp}] {text}", flush=True)

    def _http_loop(self) -> None:
        node = self
        static = Path(__file__).resolve().parent / "static"
        dashboard_css = Path(__file__).resolve().parents[1] / "dashboard" / "style.css"

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if path in ("/", "/camera"):
                    self._file(static / "camera.html", "text/html; charset=utf-8")
                elif path == "/style.css":
                    self._file(dashboard_css, "text/css; charset=utf-8")
                elif path == "/state":
                    self._json(node.snapshot())
                elif path == "/health":
                    self._json({"ok": True})
                else:
                    self.send_error(404)

            def do_POST(self) -> None:
                if self.path.split("?", 1)[0] != "/event":
                    self.send_error(404)
                    return
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length > 65536:
                    self.send_error(413)
                    return
                raw = self.rfile.read(length)
                obj, error = parse_json(raw)
                if error or obj is None:
                    self._json({"accepted": False, "reason": "json"}, status=400)
                    return
                command = str(obj.get("command", "")).strip().lower()
                alarm = obj.get("alarm", None)
                if alarm is not None and type(alarm) is not bool:
                    self._json({"accepted": False, "reason": "alarm"}, status=400)
                    return
                result = node.handle_command(command, alarm=alarm)
                status = 409 if result["reason"] == "measuring" else 200
                self._json(result, status=status)

            def _json(self, obj: dict[str, Any], status: int = 200) -> None:
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _file(self, path: Path, content_type: str) -> None:
                if not path.exists():
                    self.send_error(404)
                    return
                body = path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt: str, *args: Any) -> None:
                return

        ThreadingHTTPServer.allow_reuse_address = True
        for attempt in range(20):
            try:
                self.httpd = ThreadingHTTPServer(("0.0.0.0", self.http_port), Handler)
                break
            except OSError as exc:
                if exc.errno != 98 or attempt == 19:
                    raise
                if self.stop.wait(0.25):
                    return
        self._log(f"trang camera http://127.0.0.1:{self.http_port}/")
        self.httpd.serve_forever()


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)
