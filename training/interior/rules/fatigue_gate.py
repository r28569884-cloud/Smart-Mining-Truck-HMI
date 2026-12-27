"""Pure-Python fatigue gate mirroring the Android reference thresholds.

The gate consumes per-frame EAR, MAR and normalized head-pose offsets. It is
model-agnostic, so a detector or MediaPipe adapter can feed it without Android.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from statistics import median
from typing import Mapping, Sequence


@dataclass(frozen=True)
class FatigueUpdate:
    state: str  # none, triggered, active, cleared
    level: int
    kinds: tuple[str, ...]
    text: str
    ear: float | None
    mar: float | None
    head_deviation: float | None


class FatigueGate:
    EAR_ENTER = 0.21
    EAR_EXIT = 0.26
    MAR_ENTER = 0.50
    MAR_EXIT_K = 3
    HEAD_DP = 0.20
    HEAD_DY = 0.20
    HOLD_MS = 250
    MIN_EYE_MS = 200
    MIN_YAWN_MS = 1000
    MIN_HEAD_MS = 600
    EYE_L2_SEC = 0.5
    EYE_L3_SEC = 1.5
    L2_WINDOW_MS = 60_000
    L2_COUNT_TO_L3 = 3

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._ear_active = False
        self._mar_active = False
        self._head_active = False
        self._mar_exit_count = 0
        self._start: dict[str, int | None] = {"闭眼": None, "打哈欠": None, "低头偏头": None}
        self._last_face_ms: int | None = None
        self._baseline_p: list[float] = []
        self._baseline_y: list[float] = []
        self._last_had_alarm = False
        self._last_level = 0
        self._l2_times: deque[int] = deque()

    @staticmethod
    def _features(features: Mapping[str, float] | Sequence[float] | None) -> tuple[float | None, float | None, float | None, float | None]:
        if features is None:
            return None, None, None, None
        if isinstance(features, Mapping):
            return (features.get("ear"), features.get("mar"), features.get("p", features.get("pitch")), features.get("y", features.get("yaw")))
        values = list(features)
        if len(values) < 4:
            raise ValueError("features must contain ear, mar, pitch and yaw")
        return tuple(values[:4])  # type: ignore[return-value]

    def update(self, features: Mapping[str, float] | Sequence[float] | None, now_ms: int, yolo_closed: bool = False) -> FatigueUpdate:
        ear, mar, pitch, yaw = self._features(features)
        face_ok = ear is not None and mar is not None and pitch is not None and yaw is not None
        if face_ok:
            self._last_face_ms = now_ms
            self._baseline_p.append(float(pitch))
            self._baseline_y.append(float(yaw))
            if len(self._baseline_p) > 40:
                self._baseline_p.pop(0)
                self._baseline_y.pop(0)
        hold = self._last_face_ms is not None and now_ms - self._last_face_ms <= self.HOLD_MS

        if face_ok:
            if not self._ear_active and ear < self.EAR_ENTER:  # type: ignore[operator]
                self._ear_active = True
            elif self._ear_active and ear > self.EAR_EXIT:  # type: ignore[operator]
                self._ear_active = False
            if mar > self.MAR_ENTER:  # type: ignore[operator]
                self._mar_active = True
                self._mar_exit_count = 0
            elif self._mar_active:
                self._mar_exit_count += 1
                if self._mar_exit_count >= self.MAR_EXIT_K:
                    self._mar_active = False
            if len(self._baseline_p) >= 40:
                p0 = median(self._baseline_p)
                y0 = median(self._baseline_y)
                self._head_active = abs(float(pitch) - p0) > self.HEAD_DP or abs(float(yaw) - y0) > self.HEAD_DY
        elif not hold:
            self._ear_active = bool(yolo_closed)
            self._mar_active = False
            self._head_active = False

        active_raw = {
            "闭眼": self._ear_active or (not face_ok and yolo_closed),
            "打哈欠": self._mar_active,
            "低头偏头": self._head_active,
        }
        for kind, active in active_raw.items():
            if active and self._start[kind] is None:
                self._start[kind] = now_ms
            elif not active:
                self._start[kind] = None
        min_ms = {"闭眼": self.MIN_EYE_MS, "打哈欠": self.MIN_YAWN_MS, "低头偏头": self.MIN_HEAD_MS}
        kinds = tuple(kind for kind, start in self._start.items() if start is not None and now_ms - int(start) >= min_ms[kind])
        if not kinds:
            if self._last_had_alarm:
                self._last_had_alarm = False
                self._last_level = 0
                return FatigueUpdate("cleared", 0, (), "", ear, mar, self._head_deviation(pitch, yaw))
            return FatigueUpdate("none", 0, (), "", ear, mar, self._head_deviation(pitch, yaw))

        eye_sec = (now_ms - int(self._start["闭眼"])) / 1000.0 if self._start["闭眼"] is not None else 0.0
        level = 1
        if len(kinds) >= 2 or eye_sec > self.EYE_L2_SEC:
            level = 2
        if eye_sec > self.EYE_L3_SEC:
            level = 3
        while self._l2_times and now_ms - self._l2_times[0] > self.L2_WINDOW_MS:
            self._l2_times.popleft()
        if level >= 2 and (not self._last_had_alarm or self._last_level < 2):
            self._l2_times.append(now_ms)
        if len(self._l2_times) >= self.L2_COUNT_TO_L3:
            level = 3
        text = "疲劳：" + "+".join(kinds)
        state = "triggered" if not self._last_had_alarm or level > self._last_level else "active"
        self._last_had_alarm = True
        self._last_level = level
        return FatigueUpdate(state, level, kinds, text, ear, mar, self._head_deviation(pitch, yaw))

    def _head_deviation(self, pitch: float | None, yaw: float | None) -> float | None:
        if pitch is None or yaw is None or len(self._baseline_p) < 40:
            return None
        return max(abs(float(pitch) - median(self._baseline_p)), abs(float(yaw) - median(self._baseline_y)))


__all__ = ["FatigueGate", "FatigueUpdate"]
