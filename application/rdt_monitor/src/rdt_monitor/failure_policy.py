"""Run-scoped response to evidence-backed defect detections."""

from dataclasses import dataclass

from rdt_monitor.lifecycle import InspectionOutcome


@dataclass(frozen=True)
class FailurePolicy:
    """Freeze an operator-selected limit and response for a single run."""

    limit: int = 1
    count: str = "consecutive"
    action: str = "continue"

    def __post_init__(self) -> None:
        if isinstance(self.limit, bool) or not isinstance(self.limit, int) or not 1 <= self.limit <= 999999:
            raise ValueError("Failure limit must be between 1 and 999999")
        if self.count not in {"total", "consecutive"} or self.action not in {"continue", "stop"}:
            raise ValueError("Choose a valid failure count and action")


class FailureCounter:
    """Trigger once, counting only results with successfully saved evidence."""

    def __init__(self, policy: FailurePolicy) -> None:
        self.policy = policy
        self.total = 0
        self.consecutive = 0
        self.triggered = False

    def observe(self, outcome: InspectionOutcome, evidence_saved: bool) -> bool:
        """Return true once when the configured failure limit is reached."""
        if outcome == InspectionOutcome.DEFECT and evidence_saved:
            self.total += 1
            self.consecutive += 1
        else:
            self.consecutive = 0
        count = self.total if self.policy.count == "total" else self.consecutive
        if not self.triggered and count >= self.policy.limit:
            self.triggered = True
            return True
        return False
