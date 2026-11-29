"""Results history backed by append-only run CSV journals."""

import csv
import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from heapq import nlargest
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from PySide6.QtCore import Property, QObject, Signal, Slot

from rdt_monitor.collection import local_file
from rdt_monitor.cycle_photos import MARKER_REJECTION_FOLDER
from rdt_monitor.domain import DEFAULT_INSPECTION_FRAMES

RUN_FOLDER = re.compile(r"run-([a-f0-9]{12})")
PHOTO_FOLDER = re.compile(r"run-([a-f0-9]{12})-cycle-photos")
PHOTO_NAME = re.compile(r"cycle-([0-9]{8,})-frame-([0-9]{8,})\.jpg")
JOURNAL_NAME = "results-live.csv"
CYCLE_PHOTO = "Cycle photo"
MARK_INK_REJECTED = "Mark ink rejected"
REJECTION_NAME = re.compile(r"frame-([0-9]{8,})\.json")


class ResultTimeline(QObject):
    """Keep recent timeline points while recording every received result to CSV."""

    changed = Signal()
    historyChanged = Signal()
    display_limit = 500
    fields = (
        "recorded_utc",
        "recorded_local",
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
        "uut",
        "family",
        "inspection_frames",
    )

    def __init__(self, root: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.root = root.resolve()
        self.path = self.root / f"session-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}" / JOURNAL_NAME
        self._run_folder: Path | None = None
        self._journal_paths = {self.path}
        self.rows = []
        self.count = 0
        self.error = ""
        self._current = []
        self._current_photos: dict[Path, dict] = {}
        self._current_rejections: dict[Path, dict] = {}
        self._archive = None
        self._cycle_photos: dict[Path, dict] = {}
        self._marker_rejections: dict[Path, dict] = {}
        self._history_sequence = 0
        self._history = {"rows": [], "count": 0, "matched": 0, "latestRun": "", "families": [], "uuts": []}
        self._filters = None

    @Property("QVariantMap", notify=changed)
    def status(self) -> dict[str, object]:
        """Return recent points, journal path and any recording error."""
        return dict(
            rows=self.rows.copy(), count=self.count + len(self._current_photos) + len(self._current_rejections),
            path=str(self.path), error=self.error,
            folder=str(self._run_folder) if self._run_folder is not None else "",
        )

    def set_run_folder(self, folder: Path) -> None:
        """Route new results to the confirmed run's directory."""
        self._run_folder = folder.resolve()
        self.path = self._run_folder / JOURNAL_NAME
        self._journal_paths.add(self.path)
        self.changed.emit()

    def append(self, row: dict[str, object]) -> None:
        """Journal a settled result and retain its recent timeline point.

        Args:
            row (dict[str, object]): Inspection identity, verdict, score and evidence.
        """
        now = datetime.now(UTC)
        record = dict(row, recorded_utc=now.isoformat())
        self.count += 1
        self._add_display_fields(record, now, self.count)
        self._append_journal(self.path, record)
        self._current.append(record)
        self.rows = (self.rows + [record])[-self.display_limit:]
        self.changed.emit()
        if self._filters is not None:
            self._update_history()

    @property
    def has_session_results(self) -> bool:
        """Return whether this session has inspection results or committed photos."""
        return bool(self._current or self._current_photos or self._current_rejections)

    def _append_journal(self, path: Path, record: dict[str, object]) -> None:
        self._journal_paths.add(path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            journal = local_file(path.parent, path.name)
            new = not journal.exists()
            with journal.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=self.fields, extrasaction="ignore")
                if new:
                    writer.writeheader()
                journal_row = record.copy()
                if RUN_FOLDER.fullmatch(path.parent.name) and record.get("evidence"):
                    evidence = Path(record["evidence"]).absolute()
                    if evidence.is_relative_to(path.parent):
                        journal_row["evidence"] = evidence.relative_to(path.parent).as_posix()
                writer.writerow(journal_row)
        except (OSError, ValueError) as error:
            self.error = f"Live CSV recording failed: {error}"

    @Property("QVariantMap", notify=historyChanged)
    def historyStatus(self) -> dict[str, object]:
        """Return the current bounded history view and available filters."""
        return self._history.copy()

    @staticmethod
    def _add_display_fields(record: dict, timestamp: datetime, sequence: int) -> None:
        local = timestamp.astimezone()
        record.setdefault("runMode", "count_and_inspect")
        record.setdefault("recorded_local", local.isoformat())
        record.update(
            sequence=sequence,
            time=timestamp.timestamp(),
            localTime=local.strftime("%Y-%m-%d %H:%M:%S %z"),
        )

    @Slot()
    def loadHistory(self) -> None:
        """Read earlier inspection journals and cycle photos on first opening."""
        if self._archive is not None:
            self._update_history()
            return
        self._archive = []
        run_details = {}
        runs = [
            path for path in self.root.glob("run-*")
            if RUN_FOLDER.fullmatch(path.name) and not path.is_symlink() and path.resolve().parent == self.root
            and path.is_dir()
        ]
        sessions = [
            path for path in self.root.glob("session-*")
            if not path.is_symlink() and path.resolve().parent == self.root and path.is_dir()
        ]
        journals = [*self.root.glob("results-live-*.csv"), *(folder / JOURNAL_NAME for folder in runs + sessions)]
        for path in sorted(journals):
            if path in self._journal_paths or path.is_symlink():
                continue
            try:
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    for record in csv.DictReader(stream):
                        if record.get("verdict") == CYCLE_PHOTO:
                            continue
                        try:
                            recorded = datetime.fromisoformat(record["recorded_utc"])
                            if recorded.utcoffset() is None:
                                continue
                            record["cycle"] = int(record["cycle"])
                            record["frame"] = int(record["frame"]) if record.get("frame") else ""
                        except (KeyError, TypeError, ValueError):
                            continue
                        run = record.get("run", "")
                        frame_count = record.get("inspection_frames")
                        record["inspection_frames"] = (
                            int(frame_count) if frame_count in ("1", str(DEFAULT_INSPECTION_FRAMES)) else None
                        )
                        if path.name == JOURNAL_NAME and RUN_FOLDER.fullmatch(path.parent.name) and record.get("evidence"):
                            evidence = Path(record["evidence"])
                            if not evidence.is_absolute():
                                try:
                                    candidate = (path.parent / evidence).resolve()
                                    record["evidence"] = str(candidate) if candidate.is_relative_to(path.parent) else ""
                                except (OSError, RuntimeError, ValueError):
                                    record["evidence"] = ""
                        if not record.get("uut") or not record.get("family") or record["inspection_frames"] is None:
                            if run not in run_details:
                                run_details[run] = self._read_run_details(run)
                            _, uut, family, _, inspection_frames = run_details[run]
                            record["uut"] = record.get("uut") or uut
                            record["family"] = record.get("family") or family
                            record["inspection_frames"] = record["inspection_frames"] or inspection_frames
                        self._history_sequence -= 1
                        self._add_display_fields(record, recorded, self._history_sequence)
                        self._archive.append(record)
            except (OSError, UnicodeError, csv.Error):
                continue
        photo_folders = [
            path for path in self.root.glob("run-*-cycle-photos") if PHOTO_FOLDER.fullmatch(path.name)
        ] + [folder / "cycle-photos" for folder in runs]
        self._index_cycle_photos(
            path
            for directory in photo_folders
            if not directory.is_symlink()
            for path in directory.glob("cycle-*-frame-*.jpg")
        )
        self._index_marker_rejections(
            path for folder in runs for path in (folder / MARKER_REJECTION_FOLDER).glob("frame-*.json")
        )
        self._update_history()

    def add_cycle_photos(self, paths: Iterable[Path]) -> None:
        """Index and journal committed photos without creating inspection rows."""
        paths = tuple(paths)
        added = self._index_cycle_photos(paths)
        journaled = False
        for path in paths:
            photo = self._cycle_photos.get(path.absolute())
            if photo is None or path.parent.name != "cycle-photos":
                continue
            saved = Path(photo["evidence"])
            if saved in self._current_photos:
                continue
            self._current_photos[saved] = photo
            self._append_journal(saved.parent.parent / JOURNAL_NAME, photo)
            journaled = True
        if journaled:
            self.changed.emit()
        if added and self._archive is not None:
            self._update_history()

    def _index_cycle_photos(self, paths: Iterable[Path]) -> bool:
        added = False
        identities = {}
        for path in paths:
            directory = path.parent
            if directory.name == "cycle-photos":
                run_dir = directory.parent
                folder_match = RUN_FOLDER.fullmatch(run_dir.name)
            else:
                run_dir = directory
                folder_match = PHOTO_FOLDER.fullmatch(run_dir.name)
            photo_match = PHOTO_NAME.fullmatch(path.name)
            if folder_match is None or photo_match is None:
                continue
            try:
                if (
                    path.is_symlink() or directory.is_symlink() or run_dir.is_symlink()
                    or run_dir.resolve().parent != self.root or directory.resolve() != directory.absolute()
                ):
                    continue
                path = path.resolve(strict=True)
                if path in self._cycle_photos or not path.is_file():
                    continue
                recorded = datetime.fromtimestamp(path.stat().st_mtime, UTC)
                cycle, frame = map(int, photo_match.groups())
            except (OSError, RuntimeError, OverflowError, ValueError):
                continue
            run = folder_match[1]
            if run not in identities:
                identities[run] = self._read_run_details(run)
            specimen, uut, family, inspection_enabled, inspection_frames = identities[run]
            record = dict(
                recorded_utc=recorded.isoformat(),
                run=run, specimen=specimen, uut=uut, family=family,
                cycle=cycle, frame=frame,
                verdict=CYCLE_PHOTO, score="", evidence=str(path), cyclePhoto=True,
                runMode="count_and_inspect" if inspection_enabled else "count_and_save",
                inspection_frames=inspection_frames,
            )
            self._history_sequence -= 1
            self._add_display_fields(record, recorded, self._history_sequence)
            self._cycle_photos[path] = record
            added = True
        return added

    def add_marker_rejections(self, paths: Iterable[Path]) -> None:
        """Add recently committed Position mark evidence to this session's Timeline."""
        paths = tuple(paths)
        changed = self._index_marker_rejections(paths)
        current_count = len(self._current_rejections)
        for path in paths:
            photo = path.with_suffix(".jpg").absolute()
            if photo in self._marker_rejections:
                self._current_rejections[photo] = self._marker_rejections[photo]
        if current_count != len(self._current_rejections):
            self.changed.emit()
        if changed and self._archive is not None:
            self._update_history()

    def _index_marker_rejections(self, paths: Iterable[Path]) -> bool:
        added = False
        identities = {}
        for path in paths:
            directory = path.parent
            run_dir = directory.parent
            folder_match = RUN_FOLDER.fullmatch(run_dir.name)
            match = REJECTION_NAME.fullmatch(path.name)
            if directory.name != MARKER_REJECTION_FOLDER or folder_match is None or match is None:
                continue
            try:
                if run_dir.resolve().parent != self.root or directory.resolve() != directory.absolute():
                    continue
                photo = local_file(directory, path.with_suffix(".jpg").name)
                if photo in self._marker_rejections:
                    continue
                with local_file(directory, path.name).open("rb") as stream:
                    content = stream.read(8193)
                if len(content) > 8192:
                    continue
                metadata = json.loads(content)
                frame = int(match[1])
                if not isinstance(metadata, dict) or metadata.get("frame_id") != frame:
                    continue
                recorded = datetime.fromisoformat(metadata["recorded_utc"])
                score, threshold = metadata["score"], metadata["threshold"]
                score_valid = score is None or type(score) in (int, float) and isfinite(score) and 0 <= score <= 1
                if (
                    recorded.utcoffset() is None
                    or type(threshold) not in (int, float) or not isfinite(threshold) or not 0 < threshold <= 1
                    or not score_valid
                ):
                    continue
                reason, arm = metadata["reason"], metadata["arm"]
                if not isinstance(reason, str) or arm not in ("", "left", "right", "top", "bottom"):
                    continue
            except (OSError, RuntimeError, KeyError, TypeError, ValueError, OverflowError):
                continue
            run = folder_match[1]
            if run not in identities:
                identities[run] = self._read_run_details(run)
            specimen, uut, family, _, _ = identities[run]
            record = dict(
                run=run, specimen=specimen, uut=uut, family=family, cycle="", frame=frame,
                verdict=MARK_INK_REJECTED, score=score, threshold=threshold, error=reason, arm=arm,
                evidence=str(photo) if photo.is_file() else "", markInkRejection=True, runMode="count_and_save",
            )
            self._history_sequence -= 1
            self._add_display_fields(record, recorded, self._history_sequence)
            record["recorded_utc"] = recorded.isoformat()
            self._marker_rejections[photo] = record
            added = True
        return added

    def _read_run_details(self, run: str) -> tuple[str, str, str, bool, int | None]:
        if not isinstance(run, str) or not re.fullmatch(r"[a-f0-9]{12}", run):
            return "", "", "", False, None
        name = f"run-{run}-setup.json"
        for folder in (self.root / f"run-{run}", self.root):
            path = folder / name
            try:
                if path.is_symlink() or folder.is_symlink() or not folder.resolve().is_relative_to(self.root):
                    continue
                with path.open("rb") as stream:
                    setup = json.loads(stream.read(262145))
                if setup["run_id"] == run:
                    configuration = setup["setup"]
                    specimen = configuration["specimen"]
                    frames = setup.get("inspection_frames")
                    return (
                        str(configuration.get("specimen_id") or ""),
                        str(specimen.get("name") or ""),
                        str(specimen.get("family") or ""),
                        setup.get("run_mode") == "count_and_inspect"
                        or ("run_mode" not in setup and configuration.get("detector") is not None),
                        frames if type(frames) is int and frames in (1, DEFAULT_INSPECTION_FRAMES) else None,
                    )
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                continue
        return "", "", "", False, None

    @Slot(bool, str, float, float, str, str, bool)
    def filterHistory(
        self, enabled: bool, run: str, start_ms: float, end_ms: float, family: str, uut: str, failures_only: bool
    ) -> None:
        """Apply history filters before limiting the displayed rows."""
        self._filters = (run, start_ms, end_ms, family, uut, failures_only) if enabled else None
        if self._archive is None:
            self.loadHistory()
        else:
            self._update_history()

    @Slot()
    def suspendHistory(self) -> None:
        """Stop updating the history view while the window is closed."""
        self._filters = None

    def _saved_inspection_details(self, row: dict) -> tuple[int | None, int | None]:
        """Read a historical representative frame and its original sampling mode."""
        evidence = row.get("evidence")
        if not evidence or row.get("score") in ("", None):
            return None, None
        path = Path(evidence)
        try:
            if path.name != "result.json" or not path.resolve(strict=True).is_relative_to(self.root):
                return None, None
            with local_file(path.parent, path.name).open("rb") as stream:
                content = stream.read(65537)
            if len(content) > 65536:
                return None, None
            metadata = json.loads(content)
            if (
                not isinstance(metadata, dict)
                or metadata.get("run_id") != row.get("run")
                or metadata.get("cycle") != row.get("cycle")
                or metadata.get("frame_id") != row.get("frame")
            ):
                return None, None
            frame = metadata.get("representative_frame_id", metadata.get("frame_id"))
            votes = metadata.get("frame_votes")
            legacy_count = None
            if not metadata.get("error"):
                if isinstance(votes, list) and len(votes) in (1, DEFAULT_INSPECTION_FRAMES):
                    legacy_count = len(votes)
                elif "frame_votes" not in metadata:
                    legacy_count = 1
            return (frame if type(frame) is int and frame >= 0 else None), legacy_count
        except (OSError, RuntimeError, ValueError):
            return None, None

    def _update_history(self) -> None:
        records = (self._archive or []) + self._current + list(self._cycle_photos.values())
        records += list(self._marker_rejections.values())
        latest = max(records, key=lambda row: (row["time"], row["sequence"]), default={})
        families = sorted({row["family"] for row in records if row.get("family")}, key=str.casefold)
        uuts = []
        matches = []
        if self._filters is not None:
            run, start, end, family, uut, failures_only = self._filters
            uuts = sorted(
                {
                    row.get("uut") or row.get("specimen")
                    for row in records
                    if (row.get("uut") or row.get("specimen")) and (not family or row.get("family") == family)
                },
                key=str.casefold,
            )
            matches = [
                row for row in records
                if (not run or row.get("run") == run)
                and start <= row["time"] * 1000 <= end
                and (not family or row.get("family") == family)
                and (not uut or (row.get("uut") or row.get("specimen")) == uut)
                and (not failures_only or row.get("verdict") in ("Defect detected", MARK_INK_REJECTED))
            ]
        rows = nlargest(self.display_limit, matches, key=lambda row: (row["time"], row["sequence"]))
        for row in rows:
            if not (row.get("cyclePhoto") or row.get("markInkRejection")) and "representativeFrame" not in row:
                frame, frames = self._saved_inspection_details(row)
                row["representativeFrame"] = frame
                row["inspection_frames"] = row.get("inspection_frames") or frames
        self._history = dict(
            rows=rows,
            count=len(records),
            matched=len(matches),
            latestRun=latest.get("run") or "",
            families=families,
            uuts=uuts,
        )
        self.historyChanged.emit()

    def has_evidence(self, path: str) -> bool:
        """Check live ROI rows and the displayed history for an evidence path."""
        return bool(path and any(row.get("evidence") == path for row in self.rows + self._history["rows"]))

    def is_photo_evidence(self, path: Path) -> bool:
        """Recognize an indexed full-frame photo from the results directory."""
        return path in self._cycle_photos or path in self._marker_rejections

    def export(self, destination: Path) -> None:
        """Export this app session's results across all of its run journals.

        Args:
            destination (Path): User-selected CSV output path.

        Raises:
            ValueError: If the destination is the live journal or recording has failed.
            OSError: If copying fails or no results have been recorded.
        """
        if destination.resolve() in self._journal_paths:
            raise ValueError("Choose a different filename from the live CSV journal")
        if self.error:
            raise ValueError(self.error)
        temporary: Path | None = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8-sig", newline="", dir=destination.parent, delete=False
            ) as stream:
                temporary = Path(stream.name)
                writer = csv.DictWriter(stream, fieldnames=self.fields, extrasaction="ignore")
                writer.writeheader()
                records = self._current + list(self._current_photos.values()) + list(self._current_rejections.values())
                writer.writerows(sorted(records, key=lambda record: record["time"]))
            temporary.replace(destination)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
