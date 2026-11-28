"""Standalone OpenCV camera API based on camera_detection_app.CameraCapture.

Requires opencv-python and numpy. This is not a Keyence SDK: it works only
when the NR-CM01 is exposed by its driver as a video-capture device. Camera
indices identify generic devices, not a verified manufacturer or model.

Example:
    with KeyenceNRCM01Camera(camera_index=0) as camera:
        frame = camera.read()
        camera.save_snapshot("snapshot.jpg")

Run ``python keyence_nr_cm01_api.py --camera 0`` for a live preview.
"""

import argparse
from math import isclose, isfinite
from pathlib import Path
from typing import Literal, Optional

import cv2
import numpy as np


class KeyenceNRCM01Camera:
    """Capture BGR images through the existing Windows/OpenCV camera path.

    Use from a single thread. Opening verifies that a frame can be read;
    unsupported backends are released before trying the next backend.
    """

    def __init__(
        self,
        camera_index: int = 0,
        *,
        resolution: tuple[int, int] | None = None,
        fps: int | None = None,
        exposure: int | Literal["auto"] | None = None,
    ):
        """Select the video device index shown by scan_cameras()."""
        self.camera_index = camera_index
        self.cap: Optional[cv2.VideoCapture] = None
        self.backend: Optional[int] = None
        self.resolution = resolution
        self.fps = fps
        self.exposure = exposure

    def open(self) -> bool:
        """Open and verify the camera; return False if all backends fail."""
        if self.cap is not None and self.cap.isOpened():
            return True
        self.close()
        failures = []
        backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY)
        if isinstance(self.exposure, int):
            backends = (cv2.CAP_MSMF, cv2.CAP_DSHOW, cv2.CAP_ANY)
        for backend in backends:
            capture = cv2.VideoCapture(self.camera_index, backend)
            try:
                if capture.isOpened():
                    fps_accepted = self._configure(capture)
                    success, frame = capture.read()
                    if success and frame is not None:
                        self._check_format(capture, frame, fps_accepted)
                        self.cap = capture
                        self.backend = backend
                        return True
            except (cv2.error, OSError) as error:
                failures.append(str(error))
            finally:
                if self.cap is not capture:
                    capture.release()
        if failures:
            raise OSError(failures[0])
        return False

    def _configure(self, capture: cv2.VideoCapture) -> bool:
        if self.resolution is not None:
            width, height = self.resolution
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        fps_accepted = self.fps is None or capture.set(cv2.CAP_PROP_FPS, self.fps)
        if self.resolution == (1920, 1080) and self.fps == 30 and capture.getBackendName() == "DSHOW":
            # Changing FPS can renegotiate the pixel format. Request MJPEG after it for the 1080p30 profile.
            capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        if self.exposure is not None:
            backend = capture.getBackendName()
            if backend not in {"DSHOW", "MSMF"}:
                raise OSError("Exposure controls require a Windows camera driver.")
            if self.exposure == "auto":
                if not capture.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1):
                    raise OSError("The camera rejected automatic exposure.")
            else:
                if backend == "DSHOW" and not capture.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0):
                    raise OSError("The camera rejected manual exposure mode.")
                if not capture.set(cv2.CAP_PROP_EXPOSURE, self.exposure):
                    raise OSError(f"The camera rejected {1000 * 2**self.exposure:g} ms exposure.")
                if backend == "DSHOW" and capture.get(cv2.CAP_PROP_EXPOSURE) != self.exposure:
                    raise OSError("The camera did not report the requested manual exposure.")
        return fps_accepted

    def _check_format(self, capture: cv2.VideoCapture, frame: np.ndarray, fps_accepted: bool) -> None:
        if self.resolution is not None:
            height, width = frame.shape[:2]
            if (width, height) != self.resolution:
                requested_width, requested_height = self.resolution
                raise OSError(
                    f"The camera returned {width} x {height} instead of {requested_width} x {requested_height}."
                )
        if self.fps is not None:
            actual = capture.get(cv2.CAP_PROP_FPS)
            if isfinite(actual) and actual > 0:
                if not isclose(actual, self.fps, abs_tol=0.1):
                    raise OSError(f"The camera reported {actual:g} FPS instead of {self.fps} FPS.")
            elif not fps_accepted:
                raise OSError(f"The camera rejected {self.fps} FPS.")

    def read(self) -> np.ndarray:
        """Read one BGR frame; raise RuntimeError if closed or capture fails."""
        if self.cap is None or not self.cap.isOpened():
            raise RuntimeError("Camera is not open. Call open() first.")
        success, frame = self.cap.read()
        if not success or frame is None:
            raise RuntimeError(f"Failed to read camera index {self.camera_index}.")
        return frame

    def get_properties(self) -> dict:
        """Return actual width, height, FPS, index, and selected backend."""
        if self.cap is None or not self.cap.isOpened():
            raise RuntimeError("Camera is not open. Call open() first.")
        return {
            "camera_index": self.camera_index,
            "backend": self.backend,
            "width": int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "fps": self.cap.get(cv2.CAP_PROP_FPS),
        }

    def save_snapshot(self, path: str) -> Path:
        """Capture and save an image; its parent directory must exist."""
        destination = Path(path)
        if not cv2.imwrite(str(destination), self.read()):
            raise OSError(f"Failed to save snapshot to {destination}.")
        return destination

    def close(self) -> None:
        """Release the device; safe to call more than once."""
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.backend = None

    @staticmethod
    def scan_cameras(max_cameras: int = 10) -> list[int]:
        """Return readable device indices, without identifying their model."""
        available = []
        for camera_index in range(max_cameras):
            camera = KeyenceNRCM01Camera(camera_index)
            try:
                if camera.open():
                    available.append(camera_index)
            finally:
                camera.close()
        return available

    def __enter__(self) -> "KeyenceNRCM01Camera":
        """Open the camera or raise an error, for use in a with statement."""
        if not self.open():
            raise RuntimeError(
                f"Could not open camera index {self.camera_index}. "
                "Check its driver, connection, and whether another app is using it."
            )
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        """Always release the device when leaving a with statement."""
        self.close()


def main() -> None:
    """Scan devices or preview a camera until Q or Escape is pressed."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0, help="Video device index")
    parser.add_argument("--scan", action="store_true", help="List readable device indices")
    args = parser.parse_args()
    if args.scan:
        print(f"Available camera indices: {KeyenceNRCM01Camera.scan_cameras()}")
        return
    try:
        with KeyenceNRCM01Camera(args.camera) as camera:
            print(camera.get_properties())
            print("Press Q or Escape to close the preview.")
            while True:
                cv2.imshow("Keyence NR-CM01 Camera", camera.read())
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
    finally:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
