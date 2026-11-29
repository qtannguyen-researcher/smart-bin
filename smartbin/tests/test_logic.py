"""Nhánh cục bộ, schema và công thức đo."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from analysis.stats import packet_loss_pct, rtt_summary, summarise_run
from edge.logic import LocalNode
from logger.store import SessionLog
from protocol import data_payload, validate_ack, validate_data


class SchemaTest(unittest.TestCase):
    def test_payload_matches_report(self) -> None:
        raw = data_payload(
            device_id="BIN_01",
            seq=1,
            waste_type="tai_che",
            bin_status="available",
            alarm=False,
            rssi=-54,
        )
        self.assertEqual(
            json.loads(raw),
            {
                "device_id": "BIN_01",
                "seq": 1,
                "waste_type": "tai_che",
                "bin_status": "available",
                "alarm": False,
                "rssi": -54,
            },
        )

    def test_null_rssi_is_valid(self) -> None:
        obj = json.loads(
            data_payload(
                device_id="BIN_01", seq=2, waste_type="khac",
                bin_status="full", alarm=True, rssi=None,
            )
        )
        self.assertIsNone(validate_data(obj))
        self.assertIsNone(obj["rssi"])

    def test_rejects_bad_fields(self) -> None:
        base = {
            "device_id": "BIN_01",
            "seq": 1,
            "waste_type": "huu_co",
            "bin_status": "available",
            "alarm": False,
            "rssi": -40,
        }
        self.assertIsNone(validate_data(base))
        bad = dict(base, waste_type="plastic")
        self.assertEqual(validate_data(bad), "waste_type")
        self.assertEqual(validate_data(dict(base, seq=True)), "seq")
        self.assertEqual(validate_data(dict(base, alarm=0)), "alarm")
        self.assertEqual(validate_ack({"device_id": "BIN_01", "seq": 1}), None)
        self.assertEqual(validate_ack({"device_id": "BIN_01", "seq": 0}), "seq")


class LocalTest(unittest.TestCase):
    def test_boot_lcd_is_ready_and_sixteen(self) -> None:
        node = LocalNode()
        line1, line2 = node.lines()
        self.assertEqual(line1, "SAN SANG        ")
        self.assertEqual(line2, "DANG NOI MQTT   ")
        self.assertEqual(len(line1), 16)
        self.assertEqual(len(line2), 16)

    def test_one_event_one_decision_and_debounce(self) -> None:
        node = LocalNode()
        node.set_link(True)
        first = node.decide("huu_co", 10.0, 0.4)
        second = node.decide("huu_co", 10.2, 0.4)
        third = node.decide("tai_che", 10.3, 0.4)
        self.assertTrue(first.accepted)
        self.assertEqual(first.waste_type, "huu_co")
        self.assertEqual(first.lcd2, "THUNG XANH      ")
        self.assertEqual(len(first.lcd2), 16)
        self.assertFalse(first.buzzer)
        self.assertFalse(second.accepted)
        self.assertEqual(second.reason, "debounce")
        self.assertTrue(third.accepted)
        self.assertEqual(third.waste_type, "tai_che")

    def test_classify_while_link_down(self) -> None:
        node = LocalNode()
        node.set_link(False)
        decision = node.decide("khac", 1.0, 0.4)
        self.assertTrue(decision.accepted)
        self.assertEqual(decision.lcd1, "KHAC            ")
        self.assertEqual(decision.lcd2, "MAT KET NOI     ")
        self.assertFalse(decision.buzzer)

    def test_hazard_maps_to_other_with_alarm(self) -> None:
        node = LocalNode()
        node.set_link(True)
        decision = node.decide("khac", 1.0, 0.4, alarm=True)
        self.assertTrue(decision.publish)
        self.assertEqual(decision.waste_type, "khac")
        self.assertTrue(decision.alarm)
        self.assertTrue(decision.buzzer)
        self.assertEqual(decision.lcd2, "COI BAT         ")

    def test_alarm_and_unknown_turn_buzzer_on(self) -> None:
        node = LocalNode()
        node.set_link(True)
        alarm = node.decide("alarm", 1.0, 0.4)
        self.assertTrue(alarm.buzzer)
        self.assertTrue(alarm.alarm)
        self.assertEqual(alarm.waste_type, "khac")
        self.assertTrue(alarm.publish)
        unknown = node.decide("pin", 2.0, 0.4)
        self.assertFalse(unknown.publish)
        self.assertTrue(unknown.buzzer)
        self.assertEqual(unknown.lcd1, "KO XAC DINH     ")

    def test_full_without_type_does_not_invent_a_packet(self) -> None:
        node = LocalNode()
        node.set_link(True)
        decision = node.decide("full", 1.0, 0.4)
        self.assertTrue(decision.accepted)
        self.assertFalse(decision.publish)
        self.assertEqual(decision.lcd2, "THUNG DAY       ")


class StoreTest(unittest.TestCase):
    def test_duplicate_seq_counts_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = SessionLog(Path(tmp), "q1", 2, 1, device_id="BIN_01")
            payload = {
                "device_id": "BIN_01",
                "seq": 1,
                "waste_type": "tai_che",
                "bin_status": "available",
                "alarm": True,
                "rssi": -54,
            }
            self.assertEqual(log.ingest(payload, 1), "stored")
            self.assertEqual(log.ingest(payload, 1), "duplicate")
            self.assertEqual(log.count(), 1)
            text = (Path(tmp) / "logger_q1.csv").read_text(encoding="utf-8")
            self.assertEqual(text.count("\n"), 2)
            self.assertIn("true", text)
            self.assertIn(",1,", text)

    def test_bad_json_shape_is_not_stored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = SessionLog(Path(tmp), "bad", None, 0, device_id="BIN_01")
            self.assertTrue(log.ingest({"seq": 1}, 0).startswith("invalid"))
            self.assertEqual(log.count(), 0)


class StatsTest(unittest.TestCase):
    def test_loss_rtt_and_timeout_exclusion(self) -> None:
        self.assertEqual(packet_loss_pct(100, 97), 3.0)
        edge = [
            {"seq": 1, "rtt_ms": 10.0, "ack_timeout": False, "rssi": -50, "rssi_valid": True, "qos": 1, "distance_m": 5, "run_id": "d5"},
            {"seq": 2, "rtt_ms": 20.0, "ack_timeout": False, "rssi": -60, "rssi_valid": True, "qos": 1, "distance_m": 5, "run_id": "d5"},
            {"seq": 3, "rtt_ms": None, "ack_timeout": True, "rssi": -55, "rssi_valid": True, "qos": 1, "distance_m": 5, "run_id": "d5"},
            {"seq": 4, "rtt_ms": None, "ack_timeout": False, "rssi": None, "rssi_valid": False, "qos": 1, "distance_m": 5, "run_id": "d5"},
        ]
        logger = [{"seq": 1, "run_id": "d5"}, {"seq": 2, "run_id": "d5"}, {"seq": 3, "run_id": "d5"}]
        summary = summarise_run(edge, logger)
        self.assertEqual(summary["n_sent"], 4)
        self.assertEqual(summary["n_received"], 3)
        self.assertEqual(summary["packet_loss_pct"], 25.0)
        self.assertEqual(summary["ack_timeouts"], 1)
        self.assertEqual(summary["rtt"]["n"], 2)
        self.assertEqual(summary["rtt"]["min"], 10.0)
        self.assertEqual(summary["rtt"]["max"], 20.0)
        self.assertIsNone(summary["rssi_mean"])
        self.assertFalse(summary["rssi_valid"])
        self.assertEqual(rtt_summary([10.0])["sd"], None)


if __name__ == "__main__":
    unittest.main()
