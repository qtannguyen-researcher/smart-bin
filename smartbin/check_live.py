"""Kiểm tra sáu kịch bản trên broker đang chạy ở 127.0.0.1:1883.

Không điền số đo cự ly. Phiên ngắn chỉ để chứng minh schema, khử trùng,
RTT và việc phân loại cục bộ khi broker tắt.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import paho.mqtt.client as mqtt

from protocol import DATA_TOPIC, data_payload

ROOT = Path(__file__).resolve().parent
PY = ROOT / ".venv" / "bin" / "python"
BROKER = "127.0.0.1"
DATA = ROOT / "data" / "livecheck"
LOGGER_PORT = 18080
EDGE_PORT = 18090
LOGGER = f"http://127.0.0.1:{LOGGER_PORT}"
EDGE = f"http://127.0.0.1:{EDGE_PORT}"


def fetch(url: str, payload: dict | None = None, timeout: float = 2.0) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data else "GET",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode())


def wait_until(predicate, seconds: float, label: str):
    deadline = time.monotonic() + seconds
    last = None
    while time.monotonic() < deadline:
        try:
            last = predicate()
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            last = exc
        else:
            if last:
                return last
        time.sleep(0.2)
    raise SystemExit(f"het gio: {label}: {last}")


def post_edge(command: str) -> dict:
    return fetch(f"{EDGE}/event", {"command": command})


def main() -> None:
    if not PY.exists():
        raise SystemExit("thieu .venv")
    if DATA.exists():
        for path in DATA.glob("*"):
            path.unlink()
    DATA.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    logger_log = open(DATA / "logger.out", "w", encoding="utf-8")
    edge_log = open(DATA / "edge.out", "w", encoding="utf-8")
    logger = subprocess.Popen(
        [str(PY), "-m", "logger", "--broker", BROKER, "--data-dir", str(DATA),
         "--run-id", "livecheck", "--http-port", str(LOGGER_PORT)],
        cwd=ROOT,
        env=env,
        stdout=logger_log,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_until(lambda: fetch(f"{LOGGER}/api/health").get("ok"), 15, "logger")
        edge = subprocess.Popen(
            [
                str(PY), "-m", "edge", "serve",
                "--broker", BROKER,
                "--logger-url", LOGGER,
                "--data-dir", str(DATA),
                "--run-id", "livecheck",
                "--distance-m", "2",
                "--qos", "0",
                "--http-port", str(EDGE_PORT),
            ],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=edge_log,
            stderr=subprocess.STDOUT,
        )
        try:
            state = wait_until(
                lambda: (snap := fetch(f"{EDGE}/state")) and snap.get("mqtt_connected") and snap,
                20,
                "edge mqtt",
            )
            assert "SAN SANG" in state["lcd1"] or state["waste_type"] is None
            assert state["link"] == "up"
            print("1 khoi dong: LCD san sang, MQTT noi")

            first = post_edge("huu_co")
            second = post_edge("huu_co")
            assert first["accepted"] and first["reason"] == "ok"
            assert second["reason"] == "debounce"
            state = wait_until(lambda: (snap := fetch(f"{EDGE}/state")) and snap["seq"] == 1 and snap, 5, "seq 1")
            print("2 mot su kien, mot quyet dinh; lap bi loc")

            post_edge("tai_che")
            post_edge("khac")
            state = wait_until(lambda: (snap := fetch(f"{EDGE}/state")) and snap["seq"] == 3 and snap, 5, "seq 3")
            assert state["waste_type"] == "khac"
            assert "THUNG DO" in state["lcd2"]
            print("3 ba loai ra dung nhan")

            alarm = post_edge("alarm")
            assert alarm["buzzer"] and alarm["alarm"]
            wait_until(
                lambda: any(row.get("alarm") for row in fetch(f"{LOGGER}/api/snapshot")["events"]),
                5,
                "alarm csv",
            )
            print("4 coi bat va alarm co trong logger")

            snap = fetch(f"{LOGGER}/api/snapshot")
            row = snap["events"][0]
            for key in ("device_id", "seq", "waste_type", "bin_status", "alarm", "rssi", "qos", "run_id"):
                assert key in row, key
            assert row["device_id"] == "BIN_01"
            assert row["waste_type"] in ("huu_co", "tai_che", "khac")
            print("5 logger nhan du truong")

            seq_before = fetch(f"{EDGE}/state")["seq"]
            duplicate = json.loads(data_payload(
                device_id="BIN_01", seq=1, waste_type="huu_co",
                bin_status="available", alarm=False, rssi=-40,
            ))
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="smartbin-dup-check")
            client.connect(BROKER, 1883, 30)
            client.loop_start()
            client.publish(DATA_TOPIC, json.dumps(duplicate), qos=1).wait_for_publish(2)
            time.sleep(0.5)
            client.loop_stop()
            client.disconnect()
            snap = fetch(f"{LOGGER}/api/snapshot")
            assert snap["duplicates"] >= 1
            assert snap["received_unique"] == seq_before
            print("qos 1 trung seq chi tinh mot lan")

            subprocess.run(["docker", "stop", "smartbin-mosquitto"], check=True, stdout=subprocess.DEVNULL)
            wait_until(lambda: fetch(f"{EDGE}/state").get("link") == "down", 10, "link down")
            local = post_edge("tai_che")
            assert local["accepted"]
            assert "TAI CHE" in local["lcd1"]
            assert "MAT KET NOI" in local["lcd2"]
            assert fetch(f"{EDGE}/state")["seq"] == seq_before
            print("6 phan loai cuc bo khi mat broker, seq giu nguyen")

            subprocess.run(
                [
                    "docker", "run", "-d", "--name", "smartbin-mosquitto", "--rm",
                    "-p", "0.0.0.0:1883:1883",
                    "-v", f"{ROOT}/broker/mosquitto.conf:/mosquitto/config/mosquitto.conf:ro",
                    "eclipse-mosquitto:2",
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            wait_until(lambda: fetch(f"{EDGE}/state").get("link") == "up", 25, "link up")
            post_edge("huu_co")
            state = wait_until(
                lambda: (snap := fetch(f"{EDGE}/state")) and snap["seq"] == seq_before + 1 and snap,
                5,
                "seq tiep tuc",
            )
            assert state["seq"] == seq_before + 1
            journal = (DATA / "outage_livecheck.jsonl").read_text(encoding="utf-8")
            assert "link_down" in journal and "local_classify" in journal and "link_up" in journal
            print("6b noi lai, seq tang, nhat ky ngat lien ket du ba moc")
        finally:
            edge.send_signal(15)
            try:
                edge.wait(timeout=5)
            except subprocess.TimeoutExpired:
                edge.kill()
        measure = subprocess.run(
            [
                str(PY), "-m", "edge", "measure",
                "--broker", BROKER,
                "--qos", "1",
                "--distance-m", "2",
                "--run-id", "smoke_q1",
                "--count", "8",
                "--interval", "0.25",
                "--waste", "rotate",
                "--data-dir", str(DATA),
                "--logger-url", LOGGER,
                "--http-port", "18091",
                "--ack-timeout-ms", "2000",
            ],
            cwd=ROOT,
            env=env,
        )
        if measure.returncode != 0:
            raise SystemExit(f"measure tra {measure.returncode}")
        from analysis.stats import collect
        runs = {item["run_id"]: item for item in collect(DATA)}
        smoke = runs["smoke_q1"]
        assert smoke["n_sent"] == 8, smoke
        assert smoke["n_received"] == 8, smoke
        assert smoke["packet_loss_pct"] == 0.0
        assert smoke["rtt"]["n"] == 8, smoke
        assert smoke["ack_timeouts"] == 0, smoke
        print(
            f"do 8 ban tin qos 1: loss 0, RTT TB {smoke['rtt']['mean']:.2f} ms, "
            f"SD {smoke['rtt']['sd']:.2f}, RSSI hop le {smoke['rssi_valid']}"
        )
    finally:
        logger.send_signal(15)
        try:
            logger.wait(timeout=5)
        except subprocess.TimeoutExpired:
            logger.kill()


if __name__ == "__main__":
    main()
