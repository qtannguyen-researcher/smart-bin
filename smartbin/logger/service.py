"""Subscriber MQTT, CSV, ACK và API cho dashboard."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt

from logger.store import SessionLog
from protocol import (
    ACK_TOPIC,
    DATA_TOPIC,
    DEVICE_ID,
    STATUS_TOPIC,
    ack_payload,
    parse_json,
    validate_data,
)


def _failed(reason_code: Any) -> bool:
    if hasattr(reason_code, "is_failure"):
        return bool(reason_code.is_failure)
    try:
        return int(reason_code) != 0
    except (TypeError, ValueError):
        return True


class LoggerService:
    def __init__(
        self,
        *,
        broker: str,
        port: int,
        run_id: str,
        distance_m: float | None,
        qos: int,
        data_dir: Path,
        http_host: str,
        http_port: int,
        device_id: str = DEVICE_ID,
        dashboard_dir: Path | None = None,
    ) -> None:
        self.broker = broker
        self.port = port
        self.device_id = device_id
        self.http_host = http_host
        self.http_port = http_port
        self.dashboard_dir = dashboard_dir or Path(__file__).resolve().parents[1] / "dashboard"
        self.store = SessionLog(data_dir, run_id, distance_m, qos, device_id=device_id)
        self.connected = False
        self.edge_state: dict[str, Any] | None = None
        self.lock = threading.Lock()
        self.invalid = 0
        self.duplicates = 0
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"smartbin-logger-{device_id}",
            protocol=mqtt.MQTTv311,
        )
        self.client.reconnect_delay_set(min_delay=5, max_delay=5)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.httpd: ThreadingHTTPServer | None = None

    def start(self) -> None:
        self.client.connect_async(self.broker, self.port, keepalive=30)
        self.client.loop_start()
        try:
            self._serve()
        except Exception:
            self.client.loop_stop()
            self.client.disconnect()
            raise

    def close(self) -> None:
        try:
            self.client.disconnect()
        except Exception:
            pass
        self.client.loop_stop()
        if self.httpd is not None:
            self.httpd.shutdown()

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            edge = dict(self.edge_state) if self.edge_state else None
            connected = self.connected
        events = self.store.snapshot_events()
        return {
            "ok": True,
            "broker_alive": connected,
            "session": self.store.session(),
            "edge": edge,
            "latest": events[0] if events else None,
            "events": events,
            "received_unique": self.store.count(),
            "duplicates": self.duplicates,
            "invalid": self.invalid,
        }

    def _on_connect(self, client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any) -> None:
        if _failed(reason_code):
            self._log(f"MQTT tu choi {reason_code}")
            return
        client.subscribe(DATA_TOPIC, qos=1)
        client.subscribe(STATUS_TOPIC, qos=0)
        with self.lock:
            self.connected = True
        self._log(f"nghe {DATA_TOPIC}")

    def _on_disconnect(self, client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any) -> None:
        with self.lock:
            self.connected = False
        self._log("mat broker; thu lai moi 5 giay")

    def _on_message(self, client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        obj, error = parse_json(message.payload)
        if message.topic == STATUS_TOPIC:
            if obj is not None:
                with self.lock:
                    self.edge_state = obj
            return
        if message.topic != DATA_TOPIC:
            return
        if error or obj is None:
            self.invalid += 1
            self._log("bo qua payload khong phai JSON")
            return
        if validate_data(obj, device_id=self.device_id):
            self.invalid += 1
            self._log(f"bo qua ban tin khong hop le {validate_data(obj, device_id=self.device_id)}")
            return
        result = self.store.ingest(obj, message.qos)
        if result.startswith("invalid"):
            self.invalid += 1
            return
        if result == "duplicate":
            self.duplicates += 1
            self._log(f"trung seq {obj['seq']}; khong tinh them N_received")
        self.client.publish(
            ACK_TOPIC,
            ack_payload(device_id=obj["device_id"], seq=obj["seq"]),
            qos=message.qos if message.qos in (0, 1) else 0,
        )

    def _serve(self) -> None:
        service = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if path in ("/", "/index.html"):
                    self._file(service.dashboard_dir / "index.html", "text/html; charset=utf-8")
                elif path == "/style.css":
                    self._file(service.dashboard_dir / "style.css", "text/css; charset=utf-8")
                elif path == "/app.js":
                    self._file(service.dashboard_dir / "app.js", "application/javascript; charset=utf-8")
                elif path == "/api/snapshot":
                    self._json(service.snapshot())
                elif path == "/api/health":
                    self._json({"ok": True, "broker_alive": service.connected})
                else:
                    self.send_error(404)

            def do_POST(self) -> None:
                path = self.path.split("?", 1)[0]
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length > 65536:
                    self.send_error(413)
                    return
                raw = self.rfile.read(length)
                obj, error = parse_json(raw)
                if error or obj is None:
                    self._json({"ok": False, "error": "json"}, status=400)
                    return
                if path == "/api/session":
                    distance = obj.get("distance_m")
                    if distance is not None:
                        distance = float(distance)
                    qos = int(obj.get("qos", service.store.qos))
                    if qos not in (0, 1):
                        self._json({"ok": False, "error": "qos"}, status=400)
                        return
                    service.store.set_session(str(obj.get("run_id", "")), distance, qos)
                    service._log(f"phien {service.store.run_id} cu ly {distance} qos {qos}")
                    self._json({"ok": True, "session": service.store.session()})
                    return
                if path == "/api/edge-state":
                    with service.lock:
                        service.edge_state = obj
                    self._json({"ok": True})
                    return
                self.send_error(404)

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
        self.httpd = ThreadingHTTPServer((self.http_host, self.http_port), Handler)
        self._log(f"dashboard http://{self.http_host}:{self.http_port}/")
        self.httpd.serve_forever()

    def _log(self, text: str) -> None:
        stamp = datetime.now().isoformat(timespec="milliseconds")
        print(f"[logger {stamp}] {text}", flush=True)
