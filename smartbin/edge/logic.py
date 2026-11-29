"""Nhánh cục bộ: lọc nhiễu ngắn, ánh xạ loại rác, LCD 16×2 và còi.

Nhánh này không đợi Wi-Fi hay broker. Kết quả trả về trước khi có bản tin MQTT.
"""

from __future__ import annotations

from dataclasses import dataclass

from protocol import COMMANDS, LCD_BIN, LCD_WASTE, WASTE_TYPES, lcd

DEBOUNCE_S_DEFAULT = 0.4


@dataclass
class LocalDecision:
    accepted: bool
    reason: str
    publish: bool
    waste_type: str | None
    bin_status: str
    alarm: bool
    buzzer: bool
    lcd1: str
    lcd2: str


class LocalNode:
    def __init__(self) -> None:
        self.waste_type: str | None = None
        self.bin_status = "available"
        self.alarm = False
        self.buzzer = False
        self.unknown = False
        self.link_up = False
        self.phase = "boot"
        self.last_key: str | None = None
        self.last_mono: float | None = None

    def set_link(self, up: bool) -> None:
        self.link_up = up
        if up and self.phase == "boot":
            self.phase = "ready"

    def lines(self) -> tuple[str, str]:
        if self.unknown:
            line1 = lcd("KO XAC DINH")
        elif self.alarm and self.waste_type is None:
            line1 = lcd("CANH BAO")
        elif self.waste_type is None:
            line1 = lcd("SAN SANG")
        else:
            line1 = lcd(LCD_WASTE[self.waste_type])

        if self.phase != "boot" and not self.link_up:
            line2 = lcd("MAT KET NOI")
        elif self.phase == "boot":
            line2 = lcd("DANG NOI MQTT")
        elif self.buzzer:
            line2 = lcd("COI BAT")
        elif self.bin_status == "full":
            line2 = lcd("THUNG DAY")
        elif self.waste_type:
            line2 = lcd(LCD_BIN[self.waste_type])
        else:
            line2 = lcd("MQTT SAN SANG")
        return line1, line2

    def decide(
        self,
        command: str,
        now: float,
        debounce_s: float = DEBOUNCE_S_DEFAULT,
        alarm: bool | None = None,
    ) -> LocalDecision:
        command = command.strip().lower()
        key = f"{command}+alarm" if alarm else command
        if command not in COMMANDS:
            if (
                self.last_key == key
                and self.last_mono is not None
                and (now - self.last_mono) < debounce_s
            ):
                line1, line2 = self.lines()
                return LocalDecision(
                    False, "debounce", False, self.waste_type, self.bin_status,
                    self.alarm, self.buzzer, line1, line2,
                )
            self.last_key = key
            self.last_mono = now
            self.buzzer = True
            self.alarm = True
            self.unknown = True
            self.phase = "classified"
            line1, line2 = self.lines()
            return LocalDecision(
                False, "unknown", False, self.waste_type, self.bin_status,
                True, True, line1, line2,
            )

        if (
            self.last_key == key
            and self.last_mono is not None
            and (now - self.last_mono) < debounce_s
        ):
            line1, line2 = self.lines()
            return LocalDecision(
                False, "debounce", False, self.waste_type, self.bin_status,
                self.alarm, self.buzzer, line1, line2,
            )

        self.last_key = key
        self.last_mono = now
        self.unknown = False

        if command in WASTE_TYPES:
            self.waste_type = command
            self.alarm = bool(alarm)
            self.buzzer = bool(alarm)
            self.phase = "classified"
        elif command == "alarm":
            self.alarm = True
            self.buzzer = True
            if self.waste_type is None:
                self.waste_type = "khac"
            self.phase = "classified"
        elif command == "full":
            self.bin_status = "full"
            self.phase = "classified"
        elif command == "available":
            self.bin_status = "available"
            self.phase = "classified"

        publish = self.waste_type is not None
        line1, line2 = self.lines()
        return LocalDecision(
            True, "ok", publish, self.waste_type, self.bin_status,
            self.alarm, self.buzzer, line1, line2,
        )

