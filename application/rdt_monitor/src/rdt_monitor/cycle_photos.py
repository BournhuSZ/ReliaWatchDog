# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Save exact camera frames for completed cycles and Position mark rejections."""

import json
from collections import deque
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread

import cv2

from rdt_monitor.collection import atomic_bytes, local_file
from rdt_monitor.domain import SyncResult
from rdt_monitor.replay import Image

MARKER_REJECTION_FOLDER = "marker-rejection-photos"


@dataclass(frozen=True)
class PhotoProgress:
    """Counts and the most recent save error for one run."""

    saved: int
    pending: int
    missed: int
    last_error: str


class CyclePhotos:
    """Write exact cycle frames with bounded intake and asynchronous disk access."""

    def __init__(self, run_folder: Path) -> None:
        self.folder = local_file(run_folder, "cycle-photos")
        self.folder.mkdir()
        self.rejection_folder = local_file(run_folder, MARKER_REJECTION_FOLDER)
        self.finished = Event()
        self._stop = Event()
        self._lock = Lock()
        self._jobs: Queue[tuple[Image, SyncResult]] = Queue(maxsize=8)
        self._recent_paths: deque[Path] = deque(maxlen=128)
        self._saved = self._pending = self._missed = 0
        self._last_error = ""
        self._committed = 0
        self._rejection_error = ""
        self._thread = Thread(target=self._write, name="rdt-cycle-photos", daemon=True)

    def start(self) -> None:
        """Start the writer before camera callbacks can submit a cycle."""
        self._thread.start()

    def capture(self, image: Image, result: SyncResult) -> None:
        """Queue the exact return frame without waiting on storage."""
        with self._lock:
            if self._stop.is_set():
                self._miss(result, "photo writer stopped")
                return
            try:
                # Camera frames already own immutable pixels.
                self._jobs.put_nowait((image if not image.flags.writeable else image.copy(), result))
            except Full:
                self._miss(result, "photo queue full")
            else:
                if result.position_ink_rejected:
                    return
                self._pending += 1

    def stop(self) -> None:
        """Close intake and let the writer finish all accepted photos."""
        with self._lock:
            self._stop.set()

    def progress(self) -> PhotoProgress:
        """Read a coherent summary without waiting on the disk."""
        with self._lock:
            return PhotoProgress(self._saved, self._pending, self._missed, self._last_error)

    def saved_since(self, seen: int) -> tuple[int, tuple[Path, ...] | None]:
        """Return committed photos or rejection records, or request a scan after a gap."""
        with self._lock:
            pending = self._committed - seen
            if pending == 0:
                return self._committed, ()
            if pending < 0 or pending > len(self._recent_paths):
                return self._committed, None
            return self._committed, tuple(self._recent_paths)[-pending:]

    @property
    def rejection_error(self) -> str:
        """Return the most recent rejected-frame save error."""
        with self._lock:
            return self._rejection_error

    def _miss(self, result: SyncResult, reason: str) -> None:
        if result.position_ink_rejected:
            self._rejection_error = f"Frame {result.frame_id}: {reason}"
            return
        self._missed += 1
        self._last_error = f"Cycle {result.observed_cycles}, frame {result.frame_id}: {reason}"

    def _write(self) -> None:
        try:
            while True:
                try:
                    image, result = self._jobs.get(timeout=0.05)
                except Empty:
                    if self._stop.is_set() and self._jobs.empty():
                        return
                    continue
                try:
                    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 95])
                    if not ok:
                        raise OSError("JPEG encoding failed")
                    if result.position_ink_rejected:
                        path = self._write_rejection(result, encoded.tobytes())
                    else:
                        name = f"cycle-{result.observed_cycles:08d}-frame-{result.frame_id:08d}.jpg"
                        path = local_file(self.folder, name)
                        atomic_bytes(path, encoded.tobytes())
                except (OSError, RuntimeError, ValueError, cv2.error) as error:
                    with self._lock:
                        if not result.position_ink_rejected:
                            self._pending -= 1
                        self._miss(result, str(error))
                else:
                    with self._lock:
                        if not result.position_ink_rejected:
                            self._pending -= 1
                            self._saved += 1
                        self._recent_paths.append(path)
                        self._committed += 1
        finally:
            self.finished.set()

    def _write_rejection(self, result: SyncResult, encoded: bytes) -> Path:
        rejection = result.ink_rejection
        if rejection is None:
            raise ValueError("Missing Position mark rejection details")
        folder = local_file(self.folder.parent, MARKER_REJECTION_FOLDER)
        folder.mkdir(exist_ok=True)
        stem = f"frame-{result.frame_id:08d}"
        photo = local_file(folder, f"{stem}.jpg")
        record = local_file(folder, f"{stem}.json")
        metadata = dict(
            asdict(rejection),
            frame_id=result.frame_id,
            recorded_utc=datetime.now(UTC).isoformat(),
        )
        atomic_bytes(photo, encoded)
        atomic_bytes(record, json.dumps(metadata, allow_nan=False).encode("utf-8"))
        return record
