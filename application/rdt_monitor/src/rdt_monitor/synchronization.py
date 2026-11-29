"""Deterministic, fail-closed synchronization driven by visible marker transitions."""

from collections.abc import Callable
from math import isfinite

from rdt_monitor.domain import MarkerState, Observation, PositionInkRejection, SyncConfig, SyncResult, SyncState


class CycleSynchronizer:
    """Count complete bending cycles and latch coverage faults.

    Both marks must first be visibly present. Each must then become stably absent
    before their stable joint return completes one cycle. Transitional uncertainty
    never establishes absence or return. A fresh instance is required after a fault.

    Args:
        config (SyncConfig): Explicit debounce, continuity, and timeout limits.
        checkpoints (int): Number of motion checkpoints required in each cycle.
        observed_cycles (int): Cumulative count carried forward when reacquiring the start position.
    """

    def __init__(self, config: SyncConfig, *, checkpoints: int = 0, observed_cycles: int = 0) -> None:
        self.config = config
        self.state = SyncState.WAITING
        self.observed_cycles = observed_cycles
        self._last: Observation | None = None
        self._cycle_reference: float | None = None
        self._motion_started_at: float | None = None
        self._baseline_seen = False
        self._candidate: list[MarkerState | None] = [None, None]
        self._candidate_count = [0, 0]
        self._departed = [False, False]
        self._uncertain_since: list[float | None] = [None, None]
        self._checkpoints = checkpoints
        self._next_checkpoint = 0
        self._checkpoint_frames = 0
        self._checkpoint_absent = [0] * checkpoints
        self._checkpoint_armed = [False] * checkpoints
        self._return_frames: dict[int, int] = {}
        self._fault = ""
        self._fault_detail = ""
        self._recoverable = False

    def observe(
        self,
        observation: Observation,
        *,
        position_ink_rejection: Callable[[], PositionInkRejection | None] | None = None,
    ) -> SyncResult:
        """Consume a source observation without permitting silent resynchronization.

        Args:
            observation (Observation): Next frame in source order.
            position_ink_rejection: Optional final return check yielding rejection details.

        Returns:
            SyncResult: Cycle/position events or a latched unknown-coverage fault.
        """
        if self.state == SyncState.LOST:
            return self._result(observation, reason=self._fault)
        if not isfinite(observation.timestamp) or observation.timestamp < 0 or observation.frame_id < 0:
            return self.invalidate(observation, "Invalid frame identity or timestamp")
        if len(observation.checkpoints) != self._checkpoints:
            return self.invalidate(observation, "Visual checkpoint observations are incomplete")
        if self._last is not None:
            elapsed = observation.timestamp - self._last.timestamp
            if observation.frame_id != self._last.frame_id + 1:
                return self.invalidate(
                    observation, "Frame coverage gap; a marker transition may be missing", recoverable=True
                )
            if elapsed <= 0:
                return self.invalidate(
                    observation,
                    "Observation has nonmonotonic source time",
                    detail=f"Frame {self._last.frame_id} → {observation.frame_id} · Interval {elapsed * 1000:.3f} ms",
                )
            if elapsed > self.config.max_gap_seconds:
                return self.invalidate(
                    observation,
                    "Observation timing gap",
                    recoverable=True,
                    detail=(
                        f"Frame {self._last.frame_id} → {observation.frame_id} · Interval {elapsed * 1000:.3f} ms"
                        f" · Limit {self.config.max_gap_seconds * 1000:g} ms"
                    ),
                )
        self._last = observation
        position = observation.position_marker
        if position is None:
            position = MarkerState.PRESENT if observation.position_valid else MarkerState.ABSENT
        deadline_reference = self._cycle_reference if self._cycle_reference is not None else self._motion_started_at
        if (
            deadline_reference is not None
            and observation.timestamp - deadline_reference > self.config.cycle_timeout_seconds
        ):
            elapsed = observation.timestamp - deadline_reference
            phase = "since first detected departure" if self._cycle_reference is None else "since the last completed cycle"
            start_departed = "left" if self._departed[0] else "departure not confirmed"
            position_departed = "left" if self._departed[1] else "departure not confirmed"
            return self.invalidate(
                observation,
                "Bending cycle overdue",
                recoverable=True,
                detail=(
                    f"{elapsed:.2f} s {phase}, limit {self.config.cycle_timeout_seconds:g} s"
                    f" · Start {observation.marker.value} ({start_departed})"
                    f" · Position {position.value} ({position_departed})"
                    + (f" · Checkpoints {self._next_checkpoint}/{self._checkpoints}" if self._checkpoints else "")
                ),
            )
        markers = (observation.marker, position)
        for index, marker in enumerate(markers):
            if marker == MarkerState.AMBIGUOUS:
                self._candidate[index] = None
                self._candidate_count[index] = 0
                uncertain_since = self._uncertain_since[index]
                if uncertain_since is None:
                    uncertain_since = observation.timestamp
                    self._uncertain_since[index] = uncertain_since
                if observation.timestamp - uncertain_since > self.config.cycle_timeout_seconds:
                    return self.invalidate(
                        observation, "Marker remains ambiguous or obscured; transition unresolved", recoverable=True
                    )
                continue
            self._uncertain_since[index] = None
            if marker == self._candidate[index]:
                self._candidate_count[index] += 1
            else:
                self._candidate[index] = marker
                self._candidate_count[index] = 1
            if self._baseline_seen and marker == MarkerState.ABSENT:
                if self._candidate_count[index] >= self.config.stable_frames:
                    self._departed[index] = True
                    if self._motion_started_at is None:
                        self._motion_started_at = observation.timestamp
        both_visible = all(
            marker == MarkerState.PRESENT and count >= self.config.stable_frames
            for marker, count in zip(markers, self._candidate_count, strict=True)
        )
        self._observe_checkpoints(observation.checkpoints, away_from_home=MarkerState.ABSENT in markers)
        for number, state in observation.return_checks:
            self._return_frames[number] = (
                min(self.config.stable_frames, self._return_frames.get(number, 0) + 1)
                if state == MarkerState.PRESENT
                else 0
            )
        if not self._baseline_seen:
            if both_visible:
                self._baseline_seen = True
            return self._result(
                observation, reason="Waiting for both marks visible, then a full disappearance and return"
            )
        if both_visible and all(self._departed) and self._next_checkpoint == self._checkpoints:
            self._departed = [False, False]
            self._next_checkpoint = self._checkpoint_frames = 0
            self._checkpoint_absent = [0] * self._checkpoints
            self._checkpoint_armed = [False] * self._checkpoints
            self._motion_started_at = None
            self._cycle_reference = observation.timestamp
            self.state = SyncState.TRACKING
            rejection = position_ink_rejection() if position_ink_rejection is not None else None
            if rejection is not None:
                return self._result(observation, reason=rejection.reason, ink_rejection=rejection)
            self.observed_cycles += 1
            missing = tuple(
                number
                for number, _ in observation.return_checks
                if self._return_frames[number] < self.config.stable_frames
            )
            return self._result(
                observation, True, True, "Cycle complete / both marks returned; defect inspection unavailable",
                missing_return_marks=missing,
            )
        if MarkerState.AMBIGUOUS in markers:
            self.state = SyncState.WAITING
            reason = "Mark transition uncertain / waiting for clear visibility; no cycle counted"
        elif all(self._departed) and self._next_checkpoint < self._checkpoints:
            self.state = SyncState.WAITING
            reason = f"Waiting for checkpoint {self._next_checkpoint + 1} of {self._checkpoints}"
        elif self._motion_started_at is not None:
            self.state = SyncState.WAITING
            reason = "Bending / waiting for both marks to disappear and return"
        else:
            reason = "Both marks visible / waiting for bending"
        return self._result(observation, reason=reason)

    def _observe_checkpoints(self, states: tuple[MarkerState, ...], *, away_from_home: bool) -> None:
        stable = self.config.stable_frames
        for index, state in enumerate(states):
            if state == MarkerState.ABSENT:
                self._checkpoint_absent[index] = min(stable, self._checkpoint_absent[index] + 1)
                if self._checkpoint_absent[index] >= stable:
                    self._checkpoint_armed[index] = True
            else:
                self._checkpoint_absent[index] = 0
        index = self._next_checkpoint
        if index >= self._checkpoints or not all(self._departed) or not away_from_home:
            self._checkpoint_frames = 0
            return
        if self._checkpoint_armed[index] and states[index] == MarkerState.PRESENT:
            self._checkpoint_frames += 1
            if self._checkpoint_frames >= stable:
                self._next_checkpoint += 1
                self._checkpoint_frames = 0
                if self._next_checkpoint < self._checkpoints and states[self._next_checkpoint] != MarkerState.ABSENT:
                    self._checkpoint_armed[self._next_checkpoint] = False
        else:
            self._checkpoint_frames = 0

    def invalidate(
        self, observation: Observation, reason: str, *, detail: str = "", recoverable: bool = False
    ) -> SyncResult:
        """Latch a fault until an operator explicitly starts or recovers monitoring.

        Args:
            observation (Observation): Source identity associated with the fault.
            reason (str): Coverage or processing failure explanation.
            detail (str): Context captured alongside the reason.
            recoverable (bool): Whether the original camera and marker setup can be reused.

        Returns:
            SyncResult: Lost synchronization with no valid inspection event.
        """
        self.state = SyncState.LOST
        self._fault = reason
        self._fault_detail = detail
        self._recoverable = recoverable
        return self._result(observation, reason=reason)

    def _result(
        self,
        observation: Observation,
        cycle_started: bool = False,
        inspection_ready: bool = False,
        reason: str = "",
        *,
        missing_return_marks: tuple[int, ...] = (),
        ink_rejection: PositionInkRejection | None = None,
    ) -> SyncResult:
        return SyncResult(
            observation.frame_id,
            observation.timestamp,
            self.state,
            self.observed_cycles,
            cycle_started,
            inspection_ready,
            reason,
            self._fault_detail,
            missing_return_marks=missing_return_marks,
            recoverable=self._recoverable,
            baseline_ready=self._baseline_seen and self.state != SyncState.LOST,
            ink_rejection=ink_rejection,
        )
