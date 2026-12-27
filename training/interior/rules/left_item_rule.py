"""Temporal rules for bottle reminders and objects left after driver exit.

Input detections are dictionaries with normalized ``cx``/``cy`` and either a
COCO ``class_id`` or a label such as ``person``, ``backpack`` or ``bottle``.
The rule layer does not train a model. It consumes detections from the existing
YOLO model and emits transition events suitable for the Android/event adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping


@dataclass(frozen=True)
class ItemEvent:
    event_type: str
    state: str  # triggered or cleared
    level: int
    timestamp_ms: int
    duration_ms: int
    message: str


class LeftItemRule:
    ROI = (0.34, 0.20, 0.98, 0.96)
    ITEM_HOLD_MS = 2_000
    LEAVE_MS = 10_000
    ITEM_IDS = {24, 25, 26, 28, 39, 41, 63, 67, 73}
    BOTTLE_ID = 39

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._last_item_ms: int | None = None
        self._last_bottle_ms: int | None = None
        self._absent_since_ms: int | None = None
        self._bottle_active = False
        self._left_active = False

    @staticmethod
    def _value(detection: Mapping, key: str, default=None):
        if key in detection:
            return detection[key]
        return default

    def _in_roi(self, detection: Mapping) -> bool:
        cx = self._value(detection, "cx")
        cy = self._value(detection, "cy")
        try:
            return self.ROI[0] <= float(cx) <= self.ROI[2] and self.ROI[1] <= float(cy) <= self.ROI[3]
        except (TypeError, ValueError):
            return False

    def _is_person(self, detection: Mapping) -> bool:
        label = str(self._value(detection, "label", "")).lower()
        return label == "person" or self._value(detection, "class_id") == 0

    def _is_item(self, detection: Mapping) -> bool:
        label = str(self._value(detection, "label", "")).lower()
        class_id = self._value(detection, "class_id")
        return label in {"backpack", "umbrella", "handbag", "suitcase", "bottle", "cup", "laptop", "cell phone", "book", "phone"} or class_id in self.ITEM_IDS

    def _is_bottle(self, detection: Mapping) -> bool:
        label = str(self._value(detection, "label", "")).lower()
        return label == "bottle" or self._value(detection, "class_id") == self.BOTTLE_ID

    def update(self, detections: Iterable[Mapping], now_ms: int) -> list[ItemEvent]:
        person_in = False
        item_in = False
        bottle_in = False
        for detection in detections:
            if not self._in_roi(detection):
                continue
            if self._is_person(detection):
                person_in = True
            elif self._is_item(detection):
                item_in = True
                bottle_in = bottle_in or self._is_bottle(detection)
        events: list[ItemEvent] = []
        if item_in:
            self._last_item_ms = now_ms
        item_hold = self._last_item_ms is not None and now_ms - self._last_item_ms <= self.ITEM_HOLD_MS

        if bottle_in:
            self._last_bottle_ms = now_ms
        bottle_hold = self._last_bottle_ms is not None and now_ms - self._last_bottle_ms <= self.ITEM_HOLD_MS
        if bottle_in and not self._bottle_active:
            self._bottle_active = True
            events.append(ItemEvent("left_item_bottle_instant", "triggered", 1, now_ms, 0, "检测到水瓶"))
        elif self._bottle_active and not bottle_hold:
            self._bottle_active = False
            events.append(ItemEvent("left_item_bottle_instant", "cleared", 0, now_ms, 0, "水瓶移开或检测消失"))

        if person_in or not item_hold:
            if self._left_active:
                duration = max(0, now_ms - int(self._absent_since_ms or now_ms))
                events.append(ItemEvent("left_item_after_driver_exit", "cleared", 0, now_ms, duration, "驾驶员返回或遗留物消失"))
            self._absent_since_ms = None
            self._left_active = False
            return events

        # This rule intentionally follows the reference implementation. It
        # treats a stable item with no person in the ROI as a candidate exit.
        if self._absent_since_ms is None:
            self._absent_since_ms = now_ms
        duration = now_ms - self._absent_since_ms
        if duration >= self.LEAVE_MS and not self._left_active:
            self._left_active = True
            events.append(ItemEvent("left_item_after_driver_exit", "triggered", 3, now_ms, duration, f"检测到遗留物品，人员离开 {duration / 1000:.0f}s"))
        return events


__all__ = ["LeftItemRule", "ItemEvent"]
