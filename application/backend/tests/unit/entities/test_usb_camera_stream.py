# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import Mock, call
from uuid import uuid4

import cv2
import pytest
from pydantic import ValidationError

from entities.usb_camera_stream import CameraSettingsError
from pydantic_models.source import SourceType, UsbCameraSourceConfig
from services.video_stream_service import VideoStreamService


@pytest.fixture
def camera(monkeypatch: pytest.MonkeyPatch) -> Mock:
    capture = Mock()
    capture.isOpened.return_value = True
    capture.getBackendName.return_value = "MSMF"
    capture.set.return_value = True
    capture.get.side_effect = {
        cv2.CAP_PROP_FRAME_WIDTH: 1920,
        cv2.CAP_PROP_FRAME_HEIGHT: 1080,
        cv2.CAP_PROP_FPS: 29.97,
    }.__getitem__
    monkeypatch.setattr(cv2, "VideoCapture", Mock(return_value=capture))
    return capture


def test_usb_camera_settings_reach_capture(camera: Mock) -> None:
    source = UsbCameraSourceConfig(
        project_id=uuid4(),
        source_type=SourceType.USB_CAMERA,
        device_id=1400,
        width=1920,
        height=1080,
        capture_fps=30,
        exposure=-7,
    )

    VideoStreamService.get_video_stream(source)

    cv2.VideoCapture.assert_called_once_with(1400)
    assert camera.set.call_args_list == [
        call(cv2.CAP_PROP_FRAME_WIDTH, 1920),
        call(cv2.CAP_PROP_FRAME_HEIGHT, 1080),
        call(cv2.CAP_PROP_FPS, 30),
        call(cv2.CAP_PROP_EXPOSURE, -7),
    ]


def test_existing_usb_source_leaves_driver_settings_alone(camera: Mock) -> None:
    source = UsbCameraSourceConfig(project_id=uuid4(), source_type=SourceType.USB_CAMERA, device_id=0)

    VideoStreamService.get_video_stream(source)

    camera.set.assert_not_called()


def test_camera_releases_device_when_exposure_is_rejected(camera: Mock) -> None:
    source = UsbCameraSourceConfig(project_id=uuid4(), source_type=SourceType.USB_CAMERA, device_id=0, exposure="auto")
    camera.set.return_value = False

    with pytest.raises(CameraSettingsError, match="rejected automatic exposure"):
        VideoStreamService.get_video_stream(source)

    camera.set.assert_called_once_with(cv2.CAP_PROP_AUTO_EXPOSURE, 1)
    camera.release.assert_called_once_with()


def test_usb_camera_resolution_requires_both_dimensions() -> None:
    with pytest.raises(ValidationError, match="Enter both camera width and height"):
        UsbCameraSourceConfig(project_id=uuid4(), source_type=SourceType.USB_CAMERA, device_id=0, width=1920)
