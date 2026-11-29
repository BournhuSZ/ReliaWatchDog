# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Native Qt Quick transport, model, rendering and lifecycle checks without hardware."""

from dataclasses import replace
from datetime import UTC, datetime
from queue import Queue
from threading import Event
from time import monotonic
from types import SimpleNamespace

import numpy as np
import pytest
import shiboken6
from PySide6.QtCore import QObject, QSize, Qt
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

import rdt_monitor.presentation as presentation
from rdt_monitor.camera import CameraFrame, CameraStatus
from rdt_monitor.controller import MonitorController
from rdt_monitor.detection import DetectionResult, DetectionSettings
from rdt_monitor.domain import RunRecord, SyncResult, SyncState
from rdt_monitor.lifecycle import InspectionOutcome, Readiness, RunMode
from rdt_monitor.live import CycleDetection
from rdt_monitor.presentation import EventLogModel, FrameProvider, MonitorViewModel
from rdt_monitor.qml_app import create_engine
from rdt_monitor.recipes import RecipeDetector, SpecimenDetails, StoredRecipe
from rdt_monitor.replay import Region, ReplayPipeline, fixture_recipe
from rdt_monitor.result_timeline import ResultTimeline


@pytest.fixture(scope="module")
def application():
    instance = QApplication.instance() or QApplication([])
    QQuickStyle.setStyle("Fusion")
    return instance


def request(provider, url, requested=None):
    size = QSize()
    result = provider.requestImage(url.removeprefix("image://frames/"), size, requested or QSize())
    return result, size


def test_image_provider_owns_pixels_and_never_aliases_stale_identity(application):
    provider = FrameProvider()
    pixels = np.full((9, 11, 3), [12, 34, 56], dtype=np.uint8)
    first = provider.publish("preview", pixels)
    roi = provider.publish("roi", pixels)
    pixels[:] = 0
    image, size = request(provider, first)
    assert size == QSize(11, 9)
    assert image.pixelColor(0, 0).getRgb()[:3] == (56, 34, 12)
    latest = provider.publish("preview", pixels)
    assert request(provider, first)[0].isNull()
    assert request(provider, latest)[0].pixelColor(0, 0).red() == 0
    assert request(provider, roi)[0].pixelColor(0, 0).red() == 56
    provider.clear()
    assert request(provider, latest)[0].isNull()
    assert request(provider, roi)[0].isNull()


def test_event_model_retains_bounded_chronological_records(application):
    model = EventLogModel()
    for number in range(510):
        model.append("Cycle", "Counting only", "run", number, number * 10)
    roles = {name.decode(): role for role, name in model.roleNames().items()}
    assert model.rowCount() == 500
    assert model.data(model.index(0, 0), roles["cycle"]) == 10
    assert model.data(model.index(499, 0), roles["frameId"]) == 5090


def test_status_notifications_are_coalesced_and_missing_label_is_explicit(application):
    monitor = MonitorViewModel(start_timer=False)
    changed = QSignalSpy(monitor.statusChanged)
    try:
        monitor.poll()
        monitor.poll()
        assert changed.count() == 0
        monitor.startFixture("")
        assert "Enter a specimen" in monitor.status["fault"]
        assert monitor.controller.pipeline is None
        assert monitor.status["verdict"] == "Not inspected"
    finally:
        monitor.dispose()


def fixture_monitor():
    controller = MonitorController()
    controller.source = "Synthetic fixture / not camera footage"
    controller.synthetic = True
    controller.start_replay(
        "QML-TEST", fixture_recipe(), 1, factory=lambda factory, recipe: ReplayPipeline(factory, recipe, realtime=False)
    )
    controller.pipeline.join(5)
    monitor = MonitorViewModel(controller, start_timer=False)
    monitor.poll()
    return monitor


@pytest.mark.parametrize("size", [(960, 640), (1440, 900)])
def test_qml_loads_packaged_components_and_displays_exact_fixture(application, tmp_path, size):
    monitor = fixture_monitor()
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    try:
        root.resize(*size)
        QTest.qWait(150)
        image = root.findChild(QQuickItem, "cameraImage")
        assert image is not None
        assert image.width() >= 320 and image.height() >= 180
        verdict = root.findChild(QQuickItem, "latestInspection")
        verdict_bottom = verdict.mapToItem(None, 0, verdict.height()).y()
        for name in ("startInspectionButton", "stopMonitoringButton"):
            control = root.findChild(QQuickItem, name)
            assert control.mapToItem(None, 0, 0).y() >= verdict_bottom
            assert control.mapToItem(None, 0, control.height()).y() <= root.height()
        for name in ("offlineButton", "resultsButton", "settingsButton"):
            assert root.findChild(QQuickItem, name) is None
        assert image.property("source").toString() == monitor.previewSource
        assert engine.newQObject(image).property("status").toInt() == 1  # QML Image.Ready
        assert monitor.status["observed"] > 0
        assert monitor.status["inspected"] == 0
        assert "Synthetic" in monitor.status["sourceLabel"]
        assert root.findChild(QQuickItem, "cameraPreviewTitle").property("text") == monitor.status["sourceLabel"]
        assert monitor.status["verdict"] == "Not inspected"
        capture = root.grabWindow()
        assert not capture.isNull()
        assert capture.save(str(tmp_path / f"qml-preview-{size[0]}.png"))
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)
        application.processEvents()


def test_preview_freshness_does_not_imply_inspection_and_close_stays_nonblocking(application, monkeypatch):
    controller = MonitorController()
    now = [10.0]
    monkeypatch.setattr(presentation, "monotonic", lambda: now[0])
    controller.mode = "camera"
    controller.camera = SimpleNamespace(
        status=CameraStatus("Streaming", "Preview only", 0, last_received_at=10),
        trial=None,
        alive=True,
        frames=Queue(maxsize=1),
        stop=lambda: None,
    )
    controller.camera.frames.put_nowait(CameraFrame(7, 10, np.zeros((24, 32, 3), dtype=np.uint8)))
    monitor = MonitorViewModel(controller, start_timer=False)
    ready = QSignalSpy(monitor.closeReady)
    try:
        monitor.poll()
        assert monitor.status["live"]
        assert monitor.status["verdict"] == "Not inspected"
        assert monitor.status["inspected"] == 0
        assert monitor.previewSource
        controller.camera.status = replace(controller.camera.status, last_received_at=5)
        monitor.poll()
        assert not monitor.status["live"]
        assert not monitor.requestClose()
        now[0] = 13.1
        monitor.poll()
        monitor.poll()
        assert ready.count() == 1
        assert monitor.requestClose()
    finally:
        controller.camera.alive = False
        monitor.dispose()


@pytest.mark.parametrize("reason", ["", "Evidence incomplete: injected storage failure"])
def test_read_only_roi_uses_inspected_frame_and_preserves_evidence_validity(application, tmp_path, reason):
    model = tmp_path / "model.xml"
    model.write_bytes(b"contract model")
    model.with_suffix(".bin").write_bytes(b"contract weights")
    region = Region(0.25, 0.25, 0.5, 0.5)
    binding = RecipeDetector(f"detector-{'a' * 32}/model.xml", "b" * 64, "c" * 64, region, 0.5)
    worker = SimpleNamespace(
        binding=binding, results=Queue(maxsize=4), failure="", finished=Event(), stop=lambda **kw: None
    )
    worker.finished.set()
    controller = MonitorController()
    controller.start(
        RunRecord("run", "specimen", "recipe", "camera", datetime.now(UTC)),
        mode=RunMode.EXPERIMENTAL_INSPECTION,
        readiness=Readiness(),
        worker=worker,
    )
    observation = SyncResult(10, 1.0, SyncState.TRACKING, 1, True, True, "Cycle complete")
    trial = SimpleNamespace(events=Queue(maxsize=4), result=None, stopped=True, paused=False, recipe=fixture_recipe())
    trial.events.put_nowait(observation)
    controller.mode = "camera"
    controller.camera = SimpleNamespace(
        status=CameraStatus("Streaming", "Preview", 0, last_received_at=monotonic()),
        trial=trial,
        alive=True,
        frames=Queue(maxsize=1),
        stop=lambda: None,
        stop_trial=lambda: trial,
    )
    pixels = np.full((24, 32, 3), [12, 34, 56], dtype=np.uint8)
    result = DetectionResult(DetectionSettings(model, region, 0.5), 0.9, np.zeros((12, 16), dtype=np.float32), pixels)
    worker.results.put_nowait(CycleDetection(observation, result, tmp_path / "result.json", reason))
    controller.camera.frames.put_nowait(CameraFrame(99, 9, np.zeros_like(pixels)))
    monitor = MonitorViewModel(controller, start_timer=False)
    try:
        monitor.poll()
        roi, size = request(monitor.provider, monitor.roiSource)
        preview, _ = request(monitor.provider, monitor.previewSource)
        assert size == QSize(16, 12)
        assert roi.pixelColor(0, 0).getRgb()[:3] == (56, 34, 12)
        assert preview.pixelColor(0, 0).red() == 0
        assert monitor.status["defects"] == 1
        expected = InspectionOutcome.UNINSPECTED if reason else InspectionOutcome.DEFECT
        assert monitor.status["verdict"] == expected.value
        assert monitor.status["inspected"] == (0 if reason else 1)
    finally:
        monitor.dispose()


def test_camera_button_switches_command_and_retains_state_while_temporarily_disabled(application, monkeypatch):
    monitor = MonitorViewModel(start_timer=False)
    calls = []
    camera = SimpleNamespace(
        alive=True,
        status=CameraStatus("Streaming", "Injected preview", 0, last_received_at=monotonic()),
        trial=None,
        frames=Queue(maxsize=1),
        stop=lambda: None,
    )

    def connect(index):
        calls.append(("connect", index))
        monitor.controller.camera = camera
        monitor.controller.mode = "camera"
        return True

    def disconnect(now):
        calls.append(("disconnect",))
        monitor.controller.camera = None

    monkeypatch.setattr(monitor.controller, "connect_camera", connect)
    monkeypatch.setattr(monitor.controller, "disconnect_camera", disconnect)
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    preview_button = root.findChild(QQuickItem, "previewCameraConnectionButton")
    settings_button = root.findChild(QQuickItem, "cameraConnectionButton")
    try:
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        assert preview_button.property("text") == "Connect camera"
        assert preview_button.property("glyph") == "camera"

        def click(button):
            center = button.mapToItem(None, button.width() / 2, button.height() / 2).toPoint()
            QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, center)
            application.processEvents()

        click(preview_button)
        assert calls == [("connect", 0)]
        assert preview_button.property("text") == settings_button.property("text") == "Disconnect camera"
        assert preview_button.property("glyph") == "cameraOff"
        monitor._setup_open = True
        monitor.poll()
        assert not preview_button.isEnabled() and not settings_button.isEnabled()
        assert preview_button.property("text") == "Disconnect camera"
        monitor._setup_open = False
        monitor.poll()
        root.findChild(QObject, "cameraSettings").open()
        QTest.qWait(100)
        click(settings_button)
        assert calls == [("connect", 0), ("disconnect",)]
        assert preview_button.property("text") == settings_button.property("text") == "Connect camera"
        assert preview_button.property("glyph") == "camera"
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


@pytest.mark.parametrize("size", [(960, 640), (1440, 900)])
def test_camera_focus_enlarges_painted_preview_and_keeps_controls(application, size):
    monitor = MonitorViewModel(start_timer=False)
    monitor._preview = monitor.provider.publish("preview", np.zeros((480, 640, 3), dtype=np.uint8))
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    try:
        root.resize(*size)
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        QTest.qWait(80)
        image = root.findChild(QQuickItem, "cameraImage")
        controls = root.findChild(QQuickItem, "inspectionRail")
        setup = root.findChild(QQuickItem, "setupCards")
        panels = root.findChild(QQuickItem, "runPanels")
        panel_button = root.findChild(QQuickItem, "runPanelsButton")
        focus_button = root.findChild(QQuickItem, "cameraFocusButton")

        def click(button):
            center = button.mapToItem(None, button.width() / 2, button.height() / 2).toPoint()
            QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, center)
            QTest.qWait(80)

        initial_height = image.property("paintedHeight")
        assert initial_height > 180
        click(panel_button)
        assert setup.isVisible() and not panels.isVisible()
        collapsed_height = image.property("paintedHeight")
        assert collapsed_height > initial_height + 70
        monitor.events.append("While panels are hidden", "Background logging continues")
        click(focus_button)
        assert focus_button.isVisible() and controls.isVisible()
        assert setup.isVisible() and not panel_button.isVisible()
        assert not root.findChild(QQuickItem, "specimenToolbox").isVisible()
        assert image.property("paintedHeight") > collapsed_height
        assert image.property("paintedWidth") / image.property("paintedHeight") == pytest.approx(4 / 3)
        for name in (
            "runSummary", "monitoringIndicator", "runMessageBox", "startInspectionButton", "stopMonitoringButton"
        ):
            assert root.findChild(QQuickItem, name).isVisible()
        click(focus_button)
        assert setup.isVisible() and not panels.isVisible()
        click(panel_button)
        assert panels.isVisible()
        assert image.property("paintedHeight") == pytest.approx(initial_height)
        assert monitor.eventModel.rowCount() == 1
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


@pytest.mark.parametrize("light", [False, True])
def test_gui_lock_blocks_commands_shortcuts_and_close_but_keeps_preview_updates(application, light):
    monitor = MonitorViewModel(start_timer=False)
    monitor._light = light
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    unlock = root.findChild(QQuickItem, "guiUnlockButton")
    try:
        root.resize(960, 640)
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        monitor._status.update(canStart=True, canStop=True)
        monitor.statusChanged.emit()
        root.findChild(QObject, "settingsPopup").open()
        QTest.qWait(100)
        lock = root.findChild(QQuickItem, "settingsLockSwitch")
        lock_center = lock.mapToItem(None, lock.width() / 2, lock.height() / 2).toPoint()
        QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, lock_center)
        QTest.qWait(200)
        assert root.property("operationsLocked") and unlock.isEnabled()
        assert unlock.isVisible()
        for name in (
            "cameraConnectionButton",
            "previewCameraConnectionButton",
            "cameraIndex",
            "specimenField",
            "loadRecipeButton",
            "startInspectionButton",
            "stopMonitoringButton",
            "applicationMenuBar",
        ):
            assert not root.findChild(QQuickItem, name).isEnabled(), name
        for name in (
            "loadRecipeAction",
            "cameraAction",
            "offlineAction",
            "resultsAction",
            "collectionAction",
            "diagnosticsAction",
            "detailsAction",
            "lightAction",
            "settingsAction",
            "fixedSizeAction",
        ):
            assert not root.findChild(QObject, name).property("enabled"), name
        QTest.keyClick(root, Qt.Key_O, Qt.ControlModifier)
        QTest.keyClick(root, Qt.Key_Q, Qt.ControlModifier)
        assert not monitor.controller.closing
        assert not root.findChild(QObject, "cameraSetupPopup").property("visible")
        assert not root.close() and root.isVisible()
        old_source = monitor.previewSource
        monitor._preview = monitor.provider.publish("preview", np.zeros((24, 32, 3), dtype=np.uint8))
        monitor.imageChanged.emit()
        application.processEvents()
        assert monitor.previewSource != old_source
        image = root.findChild(QQuickItem, "cameraImage")
        assert image.property("source").toString() == monitor.previewSource
        monitor.events.append("While locked", "Background logging continues")
        assert monitor.eventModel.rowCount() > 0
        unlock_center = unlock.mapToItem(None, unlock.width() / 2, unlock.height() / 2).toPoint()
        QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, unlock_center)
        assert not root.property("operationsLocked")
        assert not unlock.isVisible()
        assert root.findChild(QQuickItem, "specimenField").isEnabled()
        assert root.findChild(QQuickItem, "startInspectionButton").isEnabled()
        assert root.findChild(QQuickItem, "stopMonitoringButton").isEnabled()
    finally:
        root.setProperty("operationsLocked", False)
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


def test_station_header_clock_user_settings_and_lock(application, monkeypatch):
    monkeypatch.setattr(presentation, "getuser", lambda: "LAB\\operator")
    monitor = MonitorViewModel(start_timer=False)
    original_light = monitor.lightMode
    original_overlay = monitor.overlayEnabled
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]

    def click(name):
        item = root.findChild(QQuickItem, name)
        center = item.mapToItem(None, item.width() / 2, item.height() / 2).toPoint()
        QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, center)
        QTest.qWait(50)

    try:
        root.resize(960, 640)
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        assert root.findChild(QQuickItem, "monitoringIndicator").property("statusText") == "Stopped"
        root.findChild(QObject, "viewMenu").open()
        QTest.qWait(50)
        click("settingsMenuItem")
        popup = root.findChild(QObject, "settingsPopup")
        assert popup.property("visible")
        user = root.findChild(QQuickItem, "settingsUser")
        assert user.isVisible() and user.property("text") == "Windows user · LAB\\operator"
        click("settingsLightSwitch")
        assert monitor.lightMode != original_light
        click("settingsMapSwitch")
        assert monitor.overlayEnabled != original_overlay
        click("settingsLockSwitch")
        QTest.qWait(200)
        assert root.property("operationsLocked") and not popup.property("visible")
        assert root.findChild(QQuickItem, "headerTimestamp") is None
        assert not root.findChild(QObject, "settingsAction").property("enabled")
        assert root.findChild(QQuickItem, "guiUnlockButton").isVisible()
        click("guiUnlockButton")
        assert not root.property("operationsLocked")
    finally:
        root.setProperty("operationsLocked", False)
        monitor.setLightMode(original_light)
        monitor.setOverlayEnabled(original_overlay)
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


def test_os_user_lookup_failure_is_explicit(application, monkeypatch):
    def unavailable():
        raise OSError("No OS user available")

    monkeypatch.setattr(presentation, "getuser", unavailable)
    monitor = MonitorViewModel(start_timer=False)
    try:
        assert monitor.sessionUser == "Unavailable"
    finally:
        monitor.dispose()


def test_view_menu_locks_current_dimensions_and_restores_resizing(application):
    monitor = MonitorViewModel(start_timer=False)
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    try:
        root.resize(1100, 760)
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        QTest.qWait(100)
        previous = (root.minimumWidth(), root.minimumHeight(), root.maximumWidth(), root.maximumHeight())
        action = root.findChild(QObject, "fixedSizeAction")

        def toggle_from_menu():
            root.findChild(QObject, "viewMenu").open()
            QTest.qWait(50)
            item = root.findChild(QQuickItem, "fixedSizeMenuItem")
            center = item.mapToItem(None, item.width() / 2, item.height() / 2).toPoint()
            QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, center)
            QTest.qWait(100)

        toggle_from_menu()
        assert action.property("checked")
        assert root.minimumWidth() == root.maximumWidth() == 1100
        assert root.minimumHeight() == root.maximumHeight() == 760
        root.setProperty("operationsLocked", True)
        assert not action.property("enabled") and action.property("checked")
        root.setProperty("operationsLocked", False)
        toggle_from_menu()
        assert not action.property("checked")
        assert (root.minimumWidth(), root.minimumHeight(), root.maximumWidth(), root.maximumHeight()) == previous
        root.resize(1200, 800)
        QTest.qWait(100)
        assert root.width() == 1200 and root.height() == 800
    finally:
        root.setProperty("operationsLocked", False)
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


@pytest.mark.parametrize("light", [False, True])
def test_review_commands_are_reachable_from_menus(application, monkeypatch, tmp_path, light):
    monitor = MonitorViewModel(start_timer=False, output_root=tmp_path)
    monitor._light = light
    opened = []
    monkeypatch.setattr(presentation.QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]

    def choose(menu, item):
        root.findChild(QObject, menu).open()
        QTest.qWait(60)
        control = root.findChild(QQuickItem, item)
        center = control.mapToItem(None, control.width() / 2, control.height() / 2).toPoint()
        QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, center)
        QTest.qWait(100)

    try:
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        choose("toolsMenu", "offlineMenuItem")
        popup = root.findChild(QObject, "offlinePopup")
        assert popup.property("visible")
        popup.close()
        QTest.qWait(200)
        choose("fileMenu", "resultsMenuItem")
        assert len(opened) == 1 and opened[0].toLocalFile() == tmp_path.as_posix()
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


def test_timeline_previews_selected_evidence_and_keeps_it_during_updates(application, tmp_path):
    output = tmp_path / "inspection results"
    folder = output / "run-1" / "cycle-1"
    folder.mkdir(parents=True)
    evidence = folder / "result.json"
    evidence.write_text("{}", encoding="utf-8")
    image = QImage(80, 44, QImage.Format_RGB32)
    image.fill(Qt.GlobalColor.green)
    for name in ("roi.png", "map.png", "source.png"):
        assert image.save(str(folder / name))
    monitor = MonitorViewModel(start_timer=False, output_root=output)
    monitor._status.update(runId="run-1", resultCycle=2, resultFrame=102)
    monitor._roi = monitor.provider.publish("roi", np.zeros((44, 80, 3), dtype=np.uint8))
    monitor._roi_raw = monitor.provider.publish("roiRaw", np.zeros((44, 80, 3), dtype=np.uint8))
    result = dict(run="run-1", specimen="Specimen 1", score=0.25)
    monitor.timeline.append(
        dict(
            result, cycle=1, frame=101, representativeFrame=100, verdict="No defect detected",
            evidence=str(evidence), family="Family A", uut="A",
        )
    )
    monitor.timeline.rows[0]["time"] -= 3600
    monitor.timeline.append(dict(result, cycle=2, verdict="Defect detected", evidence="", family="Family B", uut="B"))
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    try:
        root.resize(960, 640)
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)

        def click(window, item):
            point = item.mapToItem(None, item.width() / 2, item.height() / 2).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
            QTest.qWait(30)

        roi = root.findChild(QQuickItem, "inspectionRoi")
        previous = root.findChild(QQuickItem, "previousInspectionRoi")
        following = root.findChild(QQuickItem, "nextInspectionRoi")
        map_button = root.findChild(QQuickItem, "inspectionRoiMap")
        assert not any(button.property("showLabel") for button in (previous, following, map_button))
        assert roi.property("source").toString() == monitor.roiSource
        click(root, previous)
        assert roi.property("source").toString().startswith("image://frames/historicalRoi/")
        assert root.findChild(QQuickItem, "inspectionRoiDetail").property("text") == "Cycle 1 · Frame 100"
        click(root, map_button)
        assert roi.property("source").toLocalFile() == (folder / "roi.png").as_posix()
        click(root, following)
        assert roi.property("source").toString() == monitor.roiSource
        assert not following.isEnabled()

        timeline = root.findChild(QObject, "resultsTimeline")
        button = root.findChild(QQuickItem, "showResultsTimeline")
        point = button.mapToItem(None, button.width() / 2, button.height() / 2).toPoint()
        QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, point)
        assert QTest.qWaitForWindowExposed(timeline)
        assert timeline.modality() == Qt.WindowModality.NonModal
        assert timeline.transientParent() is None
        timeline.setPosition(120, 80)
        timeline.resize(780, 540)
        QTest.qWait(100)
        assert (timeline.x(), timeline.y(), timeline.width(), timeline.height()) == (120, 80, 780, 540)
        assert (root.width(), root.height()) == (960, 640)
        rows = timeline.findChild(QQuickItem, "timelineResultList")
        preview = timeline.findChild(QQuickItem, "timelineEvidencePreview")
        evidence_image = timeline.findChild(QQuickItem, "timelineEvidenceImage")
        assert rows.mapToItem(None, rows.width(), 0).x() < preview.mapToItem(None, 0, 0).x()
        assert preview.property("displayedImage") == ""
        assert timeline.property("selectedSequence") == 2

        content = rows.property("contentItem")
        first_result = next(row for row in content.childItems() if row.objectName() == "timelineResult-1")
        latest_result = next(row for row in content.childItems() if row.objectName() == "timelineResult-2")
        assert latest_result.y() < first_result.y() and latest_result.height() < 50
        click(timeline, first_result)
        assert timeline.property("selectedSequence") == 1
        assert evidence_image.property("source").toLocalFile() == (folder / "roi.png").as_posix()
        assert evidence_image.property("paintedWidth") > 0
        source_button = next(
            child
            for row in evidence_image.parentItem().parentItem().childItems()
            for child in row.childItems()
            if child.objectName() == "evidenceView-source"
        )
        click(timeline, source_button)
        assert evidence_image.property("source").toLocalFile() == (folder / "source.png").as_posix()
        monitor.timeline.append(
            dict(result, cycle=3, verdict="Defect detected", evidence="", family="Family B", uut="C")
        )
        assert timeline.property("selectedSequence") == 1
        assert evidence_image.property("source").toLocalFile() == (folder / "source.png").as_posix()
        click(timeline, timeline.findChild(QQuickItem, "timelineFailuresOnly"))
        assert timeline.property("selectedSequence") == 3
        assert preview.property("displayedImage") == ""
        click(timeline, timeline.findChild(QQuickItem, "timelineFailuresOnly"))

        def select_filter(name, index):
            control = timeline.findChild(QQuickItem, name)
            control.setProperty("currentIndex", index)
            control.activated.emit(index)

        select_filter("timelineFamilyFilter", 2)  # Family B
        assert rows.property("count") == 2
        select_filter("timelineUutFilter", 1)  # UUT B
        assert rows.property("count") == 1 and timeline.property("selectedSequence") == 2
        select_filter("timelineFamilyFilter", 0)
        select_filter("timelineTimeFilter", 1)  # Last hour
        assert rows.property("count") == 2
        select_filter("timelineTimeFilter", 2)  # Select range
        end = datetime.fromtimestamp(monitor.timeline.rows[0]["time"] + 60).replace(second=0, microsecond=0)
        timeline.findChild(QQuickItem, "timelineToTime").setProperty("timestampMs", end.timestamp() * 1000)
        assert rows.property("count") == 1
        root.setProperty("operationsLocked", True)
        assert not timeline.findChild(QQuickItem, "timelineExport").isEnabled()
        root.setProperty("operationsLocked", False)
        QTest.keyClick(timeline, Qt.Key_Escape)
        assert not timeline.isVisible() and root.isVisible()
        timeline.open()
        assert QTest.qWaitForWindowExposed(timeline)
        assert (timeline.width(), timeline.height()) == (780, 540)
        assert root.close() and not timeline.isVisible()
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


def test_timeline_cold_start_prompts_for_time_and_opens_saved_evidence(application, tmp_path):
    previous = ResultTimeline(tmp_path)
    folder = tmp_path / "older-run"
    folder.mkdir()
    evidence = folder / "result.json"
    evidence.write_text("{}", encoding="utf-8")
    image = QImage(80, 44, QImage.Format_RGB32)
    image.fill(Qt.GlobalColor.green)
    assert image.save(str(folder / "roi.png"))
    previous.append(dict(run="older-run", cycle=1, verdict="Defect detected", evidence=str(evidence), score=0.9))
    previous.append(dict(run="latest-run", cycle=1, verdict="Defect detected", evidence=str(evidence), score=0.8))
    monitor = MonitorViewModel(start_timer=False, output_root=tmp_path)
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    try:
        timeline = root.findChild(QObject, "resultsTimeline")
        timeline.open()
        assert QTest.qWaitForWindowExposed(timeline)
        rows = timeline.findChild(QQuickItem, "timelineResultList")
        hint = timeline.findChild(QQuickItem, "timelineEmptyMessage")
        control = timeline.findChild(QQuickItem, "timelineTimeFilter")
        assert control.property("currentIndex") == -1 and rows.property("count") == 0
        assert hint.isVisible() and "Select a time range" in hint.property("text")
        control.setProperty("currentIndex", 1)
        control.activated.emit(control.property("currentIndex"))
        assert rows.property("count") == 2
        timeline.close()
        timeline.open()
        assert QTest.qWaitForWindowExposed(timeline)
        assert control.property("currentIndex") == timeline.property("lastRunIndex")
        assert rows.property("count") == 1
        assert monitor.timeline.historyStatus["rows"][0]["run"] == "latest-run"
        preview = timeline.findChild(QQuickItem, "timelineEvidenceImage")
        assert preview.property("source").toLocalFile() == (folder / "roi.png").as_posix()
        assert not monitor.events._rows and not monitor.results._rows
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


def test_summary_distinguishes_valid_failures_from_alarm_and_excludes_incomplete_cycles(application):
    controller = MonitorController()
    record = RunRecord("summary-run", "specimen", "recipe", "injected", datetime.now(UTC))
    controller.start(record, mode=RunMode.EXPERIMENTAL_INSPECTION, readiness=Readiness())
    tickets = [controller.lifecycle.observe_cycle(i, i, float(i)) for i in range(1, 7)]
    controller.lifecycle.settle(tickets[1], InspectionOutcome.NEEDS_REVIEW, evidence_saved=True)
    controller.lifecycle.settle(tickets[0], InspectionOutcome.NO_DEFECT, evidence_saved=True)
    controller.lifecycle.settle(tickets[2], InspectionOutcome.DEFECT, evidence_saved=True)
    controller.lifecycle.settle(tickets[3], InspectionOutcome.DEFECT, evidence_saved=False)
    monitor = MonitorViewModel(controller, start_timer=False)
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    try:
        status = monitor.status
        assert (status["passed"], status["failed"], status["reviewed"], status["inspected"]) == (1, 1, 1, 3)
        assert status["yieldRate"] == pytest.approx(100 / 3)
        assert (status["observed"], status["pending"], status["uninspected"], status["defects"]) == (6, 2, 1, 2)
        assert status["summary"]["startMs"] == int(record.started_at.timestamp() * 1000)
        assert status["summary"]["endMs"] >= status["summary"]["startMs"]
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        reset = root.findChild(QQuickItem, "resetRunSummary")
        assert reset.isEnabled()
        assert reset.property("glyph") == "restart" and not reset.property("showLabel")
        snapshot = controller.lifecycle.snapshot
        QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, reset.mapToItem(None, reset.width() / 2, 11).toPoint())
        assert controller.lifecycle.snapshot == snapshot
        cleared = monitor.status["summary"]
        assert cleared["reset"] and cleared["endMs"] is None
        assert cleared["startMs"] >= status["summary"]["endMs"]
        assert (cleared["passed"], cleared["failed"], cleared["reviewed"]) == (0, 0, 0)
        assert not reset.isEnabled()
        controller.lifecycle.settle(tickets[4], InspectionOutcome.NO_DEFECT, evidence_saved=True)
        monitor._refresh()
        updated = monitor.status["summary"]
        assert (updated["passed"], updated["failed"], updated["reviewed"]) == (1, 0, 0)
        assert updated["startMs"] == cleared["startMs"] <= updated["endMs"]
        assert reset.isEnabled()
        controller.lifecycle.request_stop(10)
        assert controller.lifecycle.finish_stop(14, source_quiescent=True)
        monitor._refresh()
        assert monitor.status["yieldRate"] == 50.0
        assert monitor.status["summary"] == updated
        assert monitor.status["uninspected"] == 2
        controller.start(
            RunRecord("summary-next", "next", "recipe", "injected", datetime.now(UTC)),
            mode=RunMode.EXPERIMENTAL_INSPECTION,
            readiness=Readiness(),
        )
        monitor._refresh()
        assert monitor.status["yieldRate"] is None
        assert not monitor.status["summary"]["reset"]
        assert monitor.status["summary"]["endMs"] is None
        assert (monitor.status["passed"], monitor.status["failed"], monitor.status["reviewed"]) == (0, 0, 0)
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


@pytest.mark.parametrize("light", [False, True])
@pytest.mark.parametrize("size", [(960, 640), (1240, 740), (1320, 900), (1605, 1000)])
def test_reference_layout_and_summary_geometry(application, light, size):
    monitor = MonitorViewModel(start_timer=False)
    monitor._light = light
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    warnings = []
    engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))
    try:
        root.resize(*size)
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        QTest.qWait(80)
        setup = root.findChild(QQuickItem, "setupCards")
        specimen = root.findChild(QQuickItem, "specimenToolbox")
        session = root.findChild(QQuickItem, "sessionPanel")
        brand = root.findChild(QQuickItem, "brandingArea")
        assert brand.isVisible()
        assert brand.x() + brand.width() < specimen.x()
        assert specimen.y() <= brand.y() and brand.y() + brand.height() <= specimen.y() + specimen.height()
        assert specimen.y() == session.y()
        assert specimen.height() == session.height()
        assert specimen.x() + specimen.width() < session.x()
        assert session.x() + session.width() == session.parentItem().width()
        rail = root.findChild(QQuickItem, "inspectionRail")
        message_box = root.findChild(QQuickItem, "runMessageBox")
        verdict = root.findChild(QQuickItem, "latestInspection")
        assert message_box.parentItem() == verdict.parentItem() == rail
        assert message_box.y() + message_box.height() < verdict.y()
        assert message_box.width() == verdict.width() == rail.width()
        for name in ("startInspectionButton", "stopMonitoringButton"):
            control = root.findChild(QQuickItem, name)
            point = control.mapToItem(rail, 0, 0)
            assert control.property("showLabel")
            assert control.width() > control.height() == 36
            assert 0 <= point.x() and point.x() + control.width() <= rail.width()
            assert verdict.y() + verdict.height() < point.y()
            assert point.y() + control.height() <= rail.height()
        message = root.findChild(QQuickItem, "synchronizationProgress")
        assert message_box.isVisible() and message_box.property("color").alpha() == 255
        assert message.mapToItem(message_box, 0, 0).x() > 0
        assert message.property("text") == monitor.status["synchronization"]
        cycles = root.findChild(QQuickItem, "observedCycleCount")
        assert cycles.isVisible() and cycles.property("text") == "0"
        badge = root.findChild(QQuickItem, "inspectionVerdictBadge")
        verdict_region = root.findChild(QQuickItem, "inspectionVerdictRegion")
        cycle_region = root.findChild(QQuickItem, "observedCycleRegion")
        assert badge.isVisible() and badge.width() == badge.height()
        assert cycle_region.parentItem() == verdict_region.parentItem() == badge
        assert cycles.mapToItem(cycle_region, 0, 0).y() >= 0
        assert cycle_region.y() >= verdict_region.height()
        assert cycle_region.y() + cycle_region.height() == pytest.approx(badge.height())
        camera = root.findChild(QQuickItem, "cameraPanel")
        assert setup.mapToItem(None, 0, setup.height()).y() < camera.mapToItem(None, 0, 0).y()
        header = root.findChild(QQuickItem, "cameraHeader")
        connect = root.findChild(QQuickItem, "cameraConnectionButton")
        index = root.findChild(QQuickItem, "cameraIndex")
        preview_control = root.findChild(QQuickItem, "previewCameraConnectionButton")
        channel = root.findChild(QQuickItem, "cameraChannelLabel")
        badge = root.findChild(QQuickItem, "cameraPreviewBadge")
        title = root.findChild(QQuickItem, "cameraPreviewTitle")
        panel_button = root.findChild(QQuickItem, "runPanelsButton")
        focus_button = root.findChild(QQuickItem, "cameraFocusButton")
        assert preview_control.parentItem() == channel.parentItem()
        status_group = badge.parentItem()
        assert status_group.x() + status_group.width() / 2 == pytest.approx(header.width() / 2, abs=0.5)
        assert status_group.x() + status_group.width() < channel.mapToItem(header, 0, 0).x()
        assert header.height() == 30
        for button in (preview_control, panel_button, focus_button):
            assert button.width() == button.height() == 30
        for item in (title, channel, badge, preview_control, panel_button, focus_button):
            assert item.mapToItem(header, 0, item.height() / 2).y() == pytest.approx(header.height() / 2, abs=0.5)
        assert not connect.isVisible() and not index.isVisible()
        assert title.property("text") == "Camera preview"
        assert channel.property("text") == "Camera 0"
        assert (
            header.mapToItem(camera, 0, header.height()).y()
            <= root.findChild(QQuickItem, "cameraImage").mapToItem(camera, 0, 0).y()
        )
        load = root.findChild(QQuickItem, "loadRecipeButton")
        entry = root.findChild(QQuickItem, "specimenField")
        recipe = root.findChild(QQuickItem, "recipeNameLabel")
        hint = root.findChild(QQuickItem, "recipeEmptyHint")
        metadata = [
            root.findChild(QQuickItem, name)
            for name in ("recipePartLabel", "uutNameLabel", "articleNumberLabel", "recipeModelLabel")
        ]
        assert recipe.property("text") == "No recipe loaded"
        assert hint.isVisible() and load.property("highlighted")
        assert all(not label.isVisible() for label in metadata)
        monitor._status.update(
            recipeAvailable=True,
            recipeName="Controller board · current lighting",
            uutFamily="Controller boards",
            uutName="Revision A",
            articleNumber="097265187621",
            recipeModel="Model: OpenVINO IR · Threshold 0.500",
        )
        monitor.statusChanged.emit()
        QTest.qWait(50)
        assert recipe.property("text") == "Controller board · current lighting"
        assert not hint.isVisible() and not load.property("highlighted")
        assert all(label.isVisible() for label in metadata)
        assert recipe.mapToItem(specimen, recipe.width(), 0).x() < entry.mapToItem(specimen, 0, 0).x()
        assert load.mapToItem(specimen, 0, load.height()).y() < entry.mapToItem(specimen, 0, 0).y()
        assert entry.mapToItem(specimen, entry.width(), entry.height()).x() <= specimen.width()
        assert entry.mapToItem(specimen, 0, entry.height()).y() <= specimen.height()
        assert entry.width() >= 140
        for label in [recipe, *metadata]:
            assert not label.property("truncated"), label.objectName()

        lamp = root.findChild(QQuickItem, "monitoringIndicator")
        housing = root.findChild(QQuickItem, "statusLampHousing")
        assert housing.height() > housing.width()
        inset = session.property("verticalInset")
        assert lamp.mapToItem(session, 0, 0).y() == inset
        assert lamp.height() == session.height() - 2 * inset
        lamp_items = {
            item.objectName(): item
            for column in lamp.childItems()
            for row in column.childItems()
            for item in row.childItems()
        }

        def assert_lamp(active_tone, status, visible_label=None):
            assert lamp.property("tone") == active_tone
            assert lamp.property("statusText") == status
            for tone, text in [("red", "Stopped"), ("amber", "Warning"), ("green", "Running"), ("blue", "Ready")]:
                label = lamp_items[f"statusLampLabel-{tone}"]
                lens = lamp_items[f"statusLampLens-{tone}"]
                glow = lens.findChild(QQuickItem, f"statusLampGlow-{tone}")
                active = tone == active_tone
                assert label.property("text") == ((visible_label or status) if active else text)
                assert not label.property("truncated")
                assert label.property("font").bold() == active
                assert (glow.opacity() > 0) == active
                assert label.x() + label.width() < lens.x()
                assert label.y() + label.height() / 2 == pytest.approx(lens.y() + lens.height() / 2, abs=0.5)

        assert_lamp("red", "Stopped")
        assert not root.findChild(QQuickItem, "guiUnlockButton").isVisible()
        start = root.findChild(QQuickItem, "startInspectionButton")
        assert start.property("glyph") == "play"
        event = root.findChild(QQuickItem, "eventPanel")
        summary = root.findChild(QQuickItem, "runSummary")
        roi = root.findChild(QQuickItem, "roiPanel")
        assert event.mapToItem(None, event.width(), 0).x() <= roi.mapToItem(None, 0, 0).x()
        assert summary.mapToItem(setup, summary.width(), 0).x() < lamp.mapToItem(setup, 0, 0).x()
        assert summary.mapToItem(setup, 0, 0).y() == lamp.mapToItem(setup, 0, 0).y()
        assert summary.height() == lamp.height()
        assert summary.width() >= (280 if size[0] == 960 else 300)
        assert summary.mapToItem(setup, 0, summary.height()).y() <= setup.height()
        assert setup.height() < 100
        for name in ("cameraChannelLabel", "loadRecipeButton", "runSummary", "yieldChart", "resetRunSummary"):
            item = root.findChild(QQuickItem, name)
            point = item.mapToItem(None, 0, 0)
            assert 0 <= point.x() and point.x() + item.width() <= root.width()
            assert 0 <= point.y() and point.y() + item.height() <= root.height()
            if name == "yieldChart":
                summary = root.findChild(QQuickItem, "runSummary")
                relative = item.mapToItem(summary, 0, 0)
                assert relative.y() + item.height() <= summary.height() - summary.property("contentPadding")
        assert "No completed inspections" in summary.property("chartDetails")
        assert root.findChild(QQuickItem, "runSummaryEmpty").isVisible()
        assert not root.findChild(QQuickItem, "yieldChart").isVisible()
        monitor.setSpecimenId("LONG-SPECIMEN-" + "X" * 100)
        monitor._status.update(
            passed=7,
            failed=2,
            reviewed=1,
            observed=13,
            resultCycle=12,
            resultFrame=8949,
            inspected=10,
            uninspected=2,
            pending=1,
            yieldRate=70.0,
            summary=dict(
                passed=7,
                failed=2,
                reviewed=1,
                startMs=int(datetime(2026, 11, 28, 12, 0).timestamp() * 1000),
                endMs=int(datetime(2026, 11, 28, 12, 10).timestamp() * 1000),
                reset=False,
            ),
            defects=2,
            runState="Running",
            healthTone="accent",
            synchronization="Waiting for stable position",
            markerStableFrames=4,
        )
        monitor.statusChanged.emit()
        QTest.qWait(50)
        assert cycles.property("text") == "13"
        assert root.findChild(QQuickItem, "inspectionFrameLabel").property("text") == "Frame 8949"
        assert not roi.property("title")
        roi_image = root.findChild(QQuickItem, "inspectionRoi")
        assert roi_image.mapToItem(roi, 0, 0).x() <= 4
        assert roi.height() - roi_image.height() <= 8
        time_range = root.findChild(QQuickItem, "summaryDateRange")
        assert time_range.property("text") == "28-Nov-2026, 12:00 ~ 28-Nov-2026, 12:10"
        assert time_range.width() >= time_range.implicitWidth()
        assert summary.property("chartDetails").splitlines() == [
            "Pass 7 · Fail 2 · Review 1",
            "Yield 70.0%",
            "10 inspected · 1 pending · 2 uninspected",
        ]
        assert_lamp("green", "Running")
        assert message.property("text") == "Waiting for stable position · 4 stable frames required per marker state"
        summary = root.findChild(QQuickItem, "runSummary")
        chart = root.findChild(QQuickItem, "yieldChart")
        assert chart.isVisible()
        assert not root.findChild(QQuickItem, "runSummaryEmpty").isVisible()
        assert chart.mapToItem(summary, 0, chart.height()).y() <= summary.height() - summary.property("contentPadding")
        rows = [item for item in chart.childItems() if item.objectName() == "yieldRow"]
        assert len(rows) == 3
        for row, fraction, percentage in zip(rows, (0.7, 0.2, 0.1), ("70.0%", "20.0%", "10.0%"), strict=True):
            track = row.findChild(QQuickItem, "yieldTrack")
            assert track.height() >= 9
            segment = track.findChild(QQuickItem, "yieldSegment")
            assert segment.width() == pytest.approx(track.width() * fraction)
            assert row.findChild(QQuickItem, "yieldPercentage").property("text") == percentage
        alert = root.findChild(QQuickItem, "inspectionAlert")
        assert alert.isVisible()
        assert "DEFECT ALARM: 2 (latched)" in alert.property("text")
        assert message_box.property("color").name().upper() == monitor.themeColors["defectSurface"]
        assert (
            alert.mapToItem(None, 0, 0).x()
            >= root.findChild(QQuickItem, "cameraImage")
            .mapToItem(None, root.findChild(QQuickItem, "cameraImage").width(), 0)
            .x()
        )
        monitor._status.update(healthTone="review")
        monitor.statusChanged.emit()
        assert_lamp("amber", "Running · warning", "Warning")
        monitor._status.update(runState="Degraded", healthTone="review", showContinue=True)
        monitor.statusChanged.emit()
        assert start.property("text") == "Continue" and start.property("glyph") == "play"
        assert_lamp("amber", "Degraded")
        monitor._status.update(runState="Ready", healthTone="accent", showContinue=False)
        monitor.statusChanged.emit()
        assert_lamp("blue", "Ready")
        monitor._status.update(runState="Stopped", healthTone="neutral", collectionActive=True)
        monitor.statusChanged.emit()
        assert_lamp("green", "Collecting")
        monitor._status.update(cameraState="Fault")
        monitor.statusChanged.emit()
        assert_lamp("red", "Camera fault")
        monitor._status.update(
            defects=0,
            cameraState="Streaming",
            synchronizationLost=True,
            synchronization="Observation timing gap",
            synchronizationDetail="Frame 1 → 2 · Interval 900.000 ms · Limit 500 ms",
            fault="Observation timing gap",
        )
        monitor.statusChanged.emit()
        assert alert.property("text") == "Observation timing gap"
        assert message.property("text") == monitor.status["synchronizationDetail"]
        assert not warnings
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


@pytest.mark.parametrize("bound_model", [False, True])
def test_recipe_header_uses_saved_metadata_without_replacing_actual_serial(application, tmp_path, bound_model):
    detector = RecipeDetector(f"detector-{'a' * 32}/model.xml", "b" * 64, "c" * 64, Region(0.1, 0.1, 0.5, 0.5), 0.5)
    stored = StoredRecipe(
        "TRAINING-SERIAL",
        fixture_recipe(),
        960,
        540,
        detector=detector if bound_model else None,
        specimen=SpecimenDetails("Reliability part", "Lot 7") if bound_model else SpecimenDetails(),
    )
    monitor = MonitorViewModel(start_timer=False)
    try:
        monitor.setSpecimenId("ACTUAL-SERIAL")
        monitor.controller.loaded_recipe = (stored, tmp_path / "recipe.json")
        monitor._refresh()
        assert monitor.status["recipeAvailable"]
        assert monitor.specimenId == "ACTUAL-SERIAL"
        if bound_model:
            assert monitor.status["uutName"] == "Reliability part"
            assert monitor.status["recipePart"] == "Part: Reliability part · Batch: Lot 7"
            assert "OpenVINO IR" in monitor.status["recipeModel"] and "bbbbbbbbbbbb" in monitor.status["recipeModel"]
            assert "Threshold 0.500 ± 0.050" in monitor.status["recipeModel"]
            assert detector.model_sha256 in monitor.status["recipeMetadata"]
        else:
            assert monitor.status["recipePart"] == "Part: Not recorded · Batch: Not recorded"
            assert monitor.status["recipeModel"] == "Model: None · counting only"
        assert "TRAINING-SERIAL" not in monitor.status["recipePart"]
    finally:
        monitor.dispose()


def test_replay_header_does_not_present_retained_live_detector_as_active(application, tmp_path):
    monitor = fixture_monitor()
    detector = RecipeDetector(f"detector-{'a' * 32}/model.xml", "b" * 64, "c" * 64, Region(0.1, 0.1, 0.5, 0.5), 0.5)
    try:
        monitor.controller.loaded_recipe = (
            StoredRecipe("TRAINING", fixture_recipe(), 960, 540, detector),
            tmp_path / "old.json",
        )
        monitor._refresh()
        assert monitor.status["recipeModel"] == "Model: None · counting-only replay"
        assert "live recipe inactive" in monitor.status["recipePart"]
    finally:
        monitor.dispose()


def test_log_tabs_separate_event_and_inspection_results(application):
    monitor = MonitorViewModel(start_timer=False)
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    try:
        monitor.events.append("Camera connect", "Preview only")
        monitor.results.append("Defect detected", "Score 0.800 · Evidence saved", "run", 3, 42)
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        view = root.findChild(QQuickItem, "eventLog")
        tabs = root.findChild(QQuickItem, "logTabs")
        assert view.property("model") == monitor.eventModel
        row = next(item for item in view.property("contentItem").childItems() if item.objectName() == "eventLogRow")
        assert row.height() == 20
        QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, row.mapToItem(None, 12, 10).toPoint())
        QTest.qWait(50)
        details = root.findChild(QObject, "eventLogDetails")
        assert details.property("visible")
        assert details.property("description") == "Preview only"
        copy_button = root.findChild(QQuickItem, "copyEventDetails")
        QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, copy_button.mapToItem(None, 10, 10).toPoint())
        assert QApplication.clipboard().text() == details.property("description")
        assert row.height() == 20
        QTest.keyClick(root, Qt.Key_Escape)
        QTest.qWait(50)
        assert not details.property("visible")
        button = root.findChild(QQuickItem, "resultLogTab")
        QTest.mouseClick(
            root,
            Qt.LeftButton,
            Qt.NoModifier,
            button.mapToItem(None, button.width() / 2, button.height() / 2).toPoint(),
        )
        QTest.qWait(50)
        assert tabs.property("currentIndex") == 1
        assert view.property("model") == monitor.resultModel
        assert monitor.resultModel.rowCount() == 1
        assert monitor.results._rows[0]["cycle"] == 3
        assert monitor.results._rows[0]["frameId"] == 42
        assert all(row["message"] != "Defect detected" for row in monitor.events._rows)
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


def test_recipe_manager_loads_selected_file_and_preserves_serial(application, tmp_path):
    from rdt_monitor.recipes import RecipeProfile, SpecimenDetails, save_recipe

    recipe = StoredRecipe(
        "TRAINING",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile("a" * 32, "b" * 32, "Recipe A"),
        specimen=SpecimenDetails("Part A", "Lot 1", "Family A", "001234567890"),
    )
    path = tmp_path / "recipe.json"
    save_recipe(path, recipe)
    save_recipe(tmp_path / "part-b.json", replace(recipe, specimen=SpecimenDetails("Part B", "", "Family A", "")))
    save_recipe(tmp_path / "other-family.json", replace(recipe, specimen=SpecimenDetails("Part C", "", "Family B", "")))
    save_recipe(tmp_path / "revision-z.json", replace(recipe, profile=RecipeProfile("a" * 32, "c" * 32, "Revision Z")))
    monitor = MonitorViewModel(start_timer=False)
    monitor.setSpecimenId("ACTUAL")
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]
    try:
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        root.findChild(QObject, "loadRecipeAction").trigger(None)
        QTest.qWait(50)
        popup = root.findChild(QObject, "recipeManager")
        assert popup.property("visible")
        library = monitor.recipeLibrary
        library.setDirectory(str(tmp_path))
        QTest.qWait(50)
        families = root.findChild(QQuickItem, "recipeFamilyList")
        a, b = sorted(
            (item for item in families.property("contentItem").childItems() if item.objectName() == "recipeFamilyRow"),
            key=lambda item: item.property("text"),
        )
        assert a.property("background").property("color") != b.property("background").property("color")
        assert library.status["family"] == "Family A" and library.status["uut"] == "Part A · 001234567890"
        assert library.status["selected"] == str(path.resolve())
        assert monitor.controller.loaded_recipe is None
        uuts = root.findChild(QQuickItem, "recipeUutList")
        assert uuts.property("count") == 2
        revisions = root.findChild(QQuickItem, "recipeRevisionList")
        assert revisions.property("count") == 2
        assert not revisions.property("currentSection")
        for view, row_name in ((uuts, "recipeUutRow"), (revisions, "recipeRevisionRow")):
            first, second = [
                row for row in view.property("contentItem").childItems() if row.objectName() == row_name
            ]
            assert first.property("background").property("color") != second.property("background").property("color")
        for row, expected in ((b, "Family B"), (a, "Family A")):
            point = row.mapToItem(None, row.width() / 2, row.height() / 2).toPoint()
            QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, point)
            QTest.qWait(50)
            assert library.status["detail"]["family"] == expected
        assert library.status["selected"] == str(path.resolve())
        button = root.findChild(QQuickItem, "loadSelectedRecipe")
        assert button.isEnabled()
        QTest.mouseClick(
            root,
            Qt.LeftButton,
            Qt.NoModifier,
            button.mapToItem(None, button.width() / 2, button.height() / 2).toPoint(),
        )
        QTest.qWait(50)
        assert monitor.controller.loaded_recipe[0] == recipe
        assert monitor.specimenId == "ACTUAL"
        assert not popup.property("visible")
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)


def test_recipe_removal_confirmation_cancel_and_restore(application, tmp_path):
    from rdt_monitor.recipes import RecipeProfile, SpecimenDetails, load_recipe, save_recipe

    recipe = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile("a" * 32, "b" * 32, "Recipe A"),
        specimen=SpecimenDetails("Part A", "", "Family A", ""),
    )
    path = tmp_path / "one.json"
    save_recipe(path, recipe)
    monitor = MonitorViewModel(start_timer=False, output_root=tmp_path / "results")
    assert monitor.loadRecipe(str(path))
    engine = create_engine(monitor)
    root = engine.rootObjects()[0]

    def click(name):
        item = root.findChild(QQuickItem, name)
        assert item is not None and item.isEnabled() and item.isVisible()
        QTest.mouseClick(
            root, Qt.LeftButton, Qt.NoModifier, item.mapToItem(None, item.width() / 2, item.height() / 2).toPoint()
        )
        QTest.qWait(50)

    try:
        root.requestActivate()
        assert QTest.qWaitForWindowExposed(root)
        root.findChild(QObject, "loadRecipeAction").trigger(None)
        QTest.qWait(50)
        library = monitor.recipeLibrary
        library.setDirectory(str(tmp_path))
        library.selectFamily("Family A")
        library.selectUut("Part A")
        library.selectRecipe(str(path.resolve()))
        click("deleteRecipe")
        dialog = root.findChild(QObject, "confirmRecipeRemoval")
        assert dialog.property("visible") and path.exists()
        assert library.status["pending"]["unload"]
        monitor._setup_open = True
        assert not library.confirmRemoval()
        monitor._setup_open = False
        assert path.exists() and "Stop and finalize" in library.status["message"]
        dialog.reject()
        QTest.qWait(50)
        assert path.exists() and monitor.controller.loaded_recipe is not None
        click("deleteRecipe")
        click("confirmRemoveRecipes")
        assert not path.exists() and monitor.controller.loaded_recipe is None
        assert library.status["canRestore"]
        click("restoreDeletedRecipe")
        assert path.exists() and load_recipe(path) == recipe
    finally:
        monitor.dispose()
        root.close()
        shiboken6.delete(engine)
