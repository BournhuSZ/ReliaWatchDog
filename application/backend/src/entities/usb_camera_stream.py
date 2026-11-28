# Copyright (C) 2025 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

from math import isclose, isfinite
from typing import Literal

import cv2
from loguru import logger

from entities.base_opencv_stream import BaseOpenCVStream
from pydantic_models import SourceType


class CameraSettingsError(RuntimeError):
    """The USB camera driver could not apply a requested setting."""


class UsbCameraStream(BaseOpenCVStream):
    """Video stream implementation using USB camera via OpenCV."""

    def __init__(
        self,
        device_id: int = 0,
        *,
        width: int | None = None,
        height: int | None = None,
        capture_fps: int | None = None,
        exposure: int | Literal["auto"] | None = None,
    ) -> None:
        """Initialize USB camera stream."""
        super().__init__(source=device_id, source_type=SourceType.USB_CAMERA, device_id=device_id)
        try:
            self._configure_capture(width, height, capture_fps, exposure)
        except CameraSettingsError:
            self.release()
            raise
        except cv2.error as error:
            self.release()
            raise CameraSettingsError("The camera driver failed while applying the requested settings.") from error

    def _configure_capture(
        self,
        width: int | None,
        height: int | None,
        capture_fps: int | None,
        exposure: int | Literal["auto"] | None,
    ) -> None:
        if width is not None and height is not None:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

        if capture_fps is not None:
            accepted = self.cap.set(cv2.CAP_PROP_FPS, capture_fps)
            reported_fps = self.cap.get(cv2.CAP_PROP_FPS)
            if not isfinite(reported_fps) or reported_fps <= 0:
                if not accepted:
                    raise CameraSettingsError(f"The camera rejected the requested frame rate of {capture_fps} FPS.")
                logger.warning("Camera accepted the {} FPS request but did not report its frame rate.", capture_fps)
            elif not isclose(reported_fps, capture_fps, abs_tol=0.1):
                raise CameraSettingsError(f"The camera reported {reported_fps:g} FPS instead of {capture_fps} FPS.")

        if width is not None and height is not None:
            actual_width = self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)
            actual_height = self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
            if (actual_width, actual_height) != (width, height):
                raise CameraSettingsError(
                    f"The camera reported {actual_width:g} x {actual_height:g} instead of {width} x {height}."
                )

        if exposure is None:
            return
        if self.cap.getBackendName() not in {"MSMF", "DSHOW"}:
            raise CameraSettingsError("Exposure settings require a Windows Media Foundation or DirectShow camera.")
        if exposure == "auto":
            if not self.cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1):
                raise CameraSettingsError("The camera rejected automatic exposure.")
        elif not self.cap.set(cv2.CAP_PROP_EXPOSURE, exposure):
            raise CameraSettingsError(f"The camera rejected the requested exposure of {1000 * 2**exposure:g} ms.")

    def is_real_time(self) -> bool:
        return True
