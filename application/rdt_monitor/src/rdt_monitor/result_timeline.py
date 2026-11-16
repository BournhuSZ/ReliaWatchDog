"""Bounded results timeline with an append-only session CSV journal."""

import csv
import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Property, QObject, Signal


class ResultTimeline(QObject):
    """Keep recent timeline points while recording every received result to CSV."""

    changed = Signal()
    fields = (
        "recorded_utc",
        "run",
        "specimen",
        "cycle",
        "frame",
        "verdict",
        "score",
        "pre_clamp_score",
        "score_saturated",
        "threshold",
        "review_margin",
        "evidence",
        "error",
    )

    def __init__(self, root: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.path = root / f"results-live-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}.csv"
        self.rows = []
        self.count = 0
        self.error = ""

    @Property("QVariantMap", notify=changed)
    def status(self) -> dict[str, object]:
        """Return recent points, journal path and any recording error."""
        return dict(rows=self.rows.copy(), count=self.count, path=str(self.path), error=self.error)

    def append(self, row: dict[str, object]) -> None:
        """Journal a settled result and retain its recent timeline point.

        Args:
            row (dict[str, object]): Inspection identity, verdict, score and evidence.
        """
        now = datetime.now(UTC)
        record = dict(row, recorded_utc=now.isoformat())
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = not self.path.exists()
            with self.path.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=self.fields)
                if new:
                    writer.writeheader()
                writer.writerow({key: record.get(key, "") for key in self.fields})
                stream.flush()
        except OSError as error:
            self.error = f"Live CSV recording failed: {error}"
        self.count += 1
        record.update(time=now.timestamp(), localTime=now.astimezone().strftime("%Y-%m-%d %H:%M:%S %z"))
        self.rows = (self.rows + [record])[-500:]
        self.changed.emit()

    def export(self, destination: Path) -> None:
        """Copy the complete session journal as a snapshot without truncating it.

        Args:
            destination (Path): User-selected CSV output path.

        Raises:
            ValueError: If the destination is the live journal or recording has failed.
            OSError: If copying fails or no results have been recorded.
        """
        if destination.resolve() == self.path.resolve():
            raise ValueError("Choose a different filename from the live CSV journal")
        if self.error:
            raise ValueError(self.error)
        shutil.copyfile(self.path, destination)
