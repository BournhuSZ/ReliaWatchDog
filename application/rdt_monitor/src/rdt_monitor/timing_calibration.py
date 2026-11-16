"""Conservative timing suggestions from an operator's live marker demonstration."""

from statistics import median


class TimingCalibration:
    """Measure three clear disappearance/return cycles without running detection."""

    def __init__(self) -> None:
        self.last = None
        self.intervals = []
        self.sample_gaps = []
        self.state = None
        self.since = 0.0
        self.baseline = False
        self.departed = None
        self.returned = None
        self.durations = []
        self.cycles = []

    def observe(self, frame_id: int, timestamp: float, state: str) -> None:
        """Measure stable joint marker states on distinct, ordered preview samples.

        Args:
            frame_id (int): Original camera frame identity.
            timestamp (float): Host camera completion timestamp.
            state (str): Joint present, absent, or uncertain state.

        Raises:
            ValueError: If camera continuity is insufficient for calibration.
        """
        if self.last is not None:
            old_id, old_time = self.last
            if frame_id == old_id:
                return
            gap = timestamp - old_time
            if frame_id < old_id or gap <= 0 or gap > 0.3:
                raise ValueError("Camera sampling interrupted; restart calibration with a steady preview")
            self.intervals.append(gap / (frame_id - old_id))
            self.sample_gaps.append(gap)
        self.last = (frame_id, timestamp)
        if state != self.state:
            self.state, self.since = state, timestamp
            return
        if timestamp - self.since < 0.15:
            return
        if state == "present":
            if self.departed is not None:
                self.durations.append(self.since - self.departed)
                if self.returned is not None:
                    self.cycles.append(self.since - self.returned)
                self.returned = self.since
                self.departed = None
            elif not self.baseline:
                self.returned = self.since
            self.baseline = True
        elif state == "absent" and self.baseline and self.departed is None:
            self.departed = self.since

    def recommend(self) -> dict[str, float | int]:
        """Suggest debounce, continuity gap and cycle timeout after three cycles.

        Returns:
            dict[str, float | int]: Suggested settings and measured camera rate.

        Raises:
            ValueError: If fewer than three clear cycles have been demonstrated.
        """
        if len(self.durations) < 3 or len(self.cycles) < 3 or not self.intervals:
            raise ValueError("Demonstrate at least 3 complete cycles: both marks visible, away, then back")
        fps = 1 / median(self.intervals)
        stable = max(1, min(5, round(fps * 0.067), int(min(self.durations) * fps / 4)))
        gap = round(max(0.2, max(self.sample_gaps) * 2), 3)
        return dict(
            stable=stable, gap=gap, timeout=round(max(2.0, max(self.cycles) * 2 + 1, gap + 1), 2), fps=round(fps, 1)
        )
