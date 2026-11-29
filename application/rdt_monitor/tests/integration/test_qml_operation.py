# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Confirmed Qt Quick operation through real controller/inspection/evidence boundaries."""

import csv
import json
from dataclasses import replace
from queue import Empty, Queue
from threading import Event
from time import monotonic
from types import SimpleNamespace

import numpy as np
import pytest
import shiboken6
from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPoint, QSize, Qt
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import rdt_monitor.controller as coordination
import rdt_monitor.cycle_photos as photo_storage
import rdt_monitor.dialogs as native_dialogs
import rdt_monitor.live as inspection_storage
import rdt_monitor.presentation as presentation
from rdt_monitor.camera import CameraFrame, CameraStatus, MarkerTrial, SynchronizationFault
from rdt_monitor.controller import MonitorController
from rdt_monitor.dialogs import SetupChoice
from rdt_monitor.domain import SyncConfig
from rdt_monitor.failure_policy import FailurePolicy
from rdt_monitor.live import LiveInspection
from rdt_monitor.palette import colors
from rdt_monitor.presentation import MonitorViewModel
from rdt_monitor.qml_app import create_engine
from rdt_monitor.recipes import SpecimenDetails, StoredRecipe, load_recipe, save_inspection_recipe, save_recipe
from rdt_monitor.replay import Region, ReplayRecipe


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


def test_camera_channel_is_local_preference_independent_of_recipe(application, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    from rdt_monitor.replay import fixture_recipe

    settings = QSettings(str(tmp_path / "preferences.ini"), QSettings.IniFormat)
    monkeypatch.setattr(presentation, "QSettings", lambda *args: settings)
    settings.setValue("camera_channel", 3)
    settings.setValue("camera_capture/3", [3, 30, 11])
    path = tmp_path / "recipe.json"
    save_recipe(path, StoredRecipe("test", fixture_recipe(), 640, 480))
    original = path.read_bytes()
    monitor = MonitorViewModel(start_timer=False)
    assert monitor.status["cameraExposureMode"] == 2
    assert monitor.status["cameraExposureTime"] == 9
    monitor.setCameraCapture(3, 30, 1, 9)
    assert monitor.loadRecipe(str(path))
    assert monitor.status["cameraIndex"] == 3
    assert path.read_bytes() == original
    fresh = MonitorViewModel(start_timer=False)
    assert fresh.status["cameraIndex"] == 3
    assert fresh.status["cameraResolution"] == 3
    assert fresh.status["cameraFps"] == 30
    assert fresh.status["cameraExposureMode"] == 1
    assert fresh.status["cameraExposureTime"] == 9
    fresh.selectCameraIndex(4)
    assert fresh.status["cameraResolution"] == 0
    assert fresh.status["cameraFps"] == 0
    assert fresh.status["cameraExposureMode"] == 0
    fresh.selectCameraIndex(3)
    assert fresh.status["cameraExposureMode"] == 1
    assert fresh.controller.camera is None
    monitor.dispose()
    fresh.dispose()


def test_camera_exposure_controls_apply_auto_and_remember_manual_time(application, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    settings = QSettings(str(tmp_path / "preferences.ini"), QSettings.IniFormat)
    monkeypatch.setattr(presentation, "QSettings", lambda *args: settings)
    monitor = MonitorViewModel(start_timer=False)
    engine = create_engine(monitor)
    window = engine.rootObjects()[0]
    requests = []

    def create_camera(index, **settings):
        requests.append((index, settings["exposure"]))

    def connect_camera(index, *, factory):
        factory(index)
        return False

    monkeypatch.setattr(presentation, "create_camera", create_camera)
    monkeypatch.setattr(presentation, "CameraPreview", lambda index, *, factory: factory(index))
    monkeypatch.setattr(monitor.controller, "connect_camera", connect_camera)
    try:
        popup = window.findChild(QObject, "cameraSettings")
        mode = window.findChild(QQuickItem, "cameraExposureMode")
        time = window.findChild(QQuickItem, "cameraExposureTime")
        assert QMetaObject.invokeMethod(popup, "open")
        assert not time.isEnabled()
        assert QMetaObject.invokeMethod(mode, "activated", Q_ARG(int, 2))
        assert time.isEnabled()
        assert QMetaObject.invokeMethod(time, "activated", Q_ARG(int, 10))
        monitor.connectCamera(0)

        assert QMetaObject.invokeMethod(mode, "activated", Q_ARG(int, 1))
        assert not time.isEnabled()
        monitor.connectCamera(0)
        assert QMetaObject.invokeMethod(mode, "activated", Q_ARG(int, 2))
        assert time.isEnabled()
        assert time.property("currentIndex") == 10
        monitor.connectCamera(0)
        assert requests == [(0, -6), (0, "auto"), (0, -6)]
    finally:
        monitor.dispose()
        window.hide()


class Camera:
    def __init__(self):
        self.alive = True
        self.clock = monotonic()
        self.status = CameraStatus(
            "Streaming", "Injected acquisition", 0, width=32, height=24, last_received_at=monotonic()
        )
        self.frames = Queue(maxsize=1)
        self.trial = None
        self.frame_id = 0

    def send(self, value):
        self.frame_id += 1
        # Explicitly increasing source times, independent of how quickly tests execute.
        self.clock += 0.05
        now = self.clock
        image = np.full((24, 32, 3), value, dtype=np.uint8)
        frame = CameraFrame(self.frame_id, now, image)
        self.status = replace(self.status, last_received_at=now)
        try:
            if self.trial is not None:
                self.trial.observe(frame)
        finally:
            try:
                self.frames.get_nowait()
            except Empty:
                pass
            self.frames.put_nowait(frame)
        return frame

    def start_trial(self, recipe, capture=None, **kwargs):
        self.trial = MarkerTrial(recipe, **kwargs)
        self.trial.set_cycle_capture(capture)

    def stop_trial(self):
        trial, self.trial = self.trial, None
        if trial is not None:
            trial.request_stop()
        return trial

    def stop(self):
        self.alive = False
        self.status = replace(self.status, state="Stopped")


class Dialogs:
    def __init__(self, camera, recipe):
        self.camera, self.recipe = camera, recipe
        self.selection = None
        self.cancel = False
        self.save_cycle_photos = False
        self.calls = 0
        self.details = SpecimenDetails()
        self.during = lambda: None

    def apply_theme(self, light):
        pass

    def choose_recipe(self):
        return None

    def confirm_setup(self, recipe, selection, specimen_id, frame):
        self.calls += 1
        self.during()
        if self.cancel:
            return None
        self.selection = selection
        return SetupChoice(
            specimen_id, self.recipe, self.details, selection, 32, 24, save_cycle_photos=self.save_cycle_photos
        )


@pytest.fixture
def operation(application, tmp_path, monkeypatch):
    recipe = ReplayRecipe(SyncConfig(1, 0.2, 4), Region(0, 0, 0.5, 1), Region(0.5, 0, 0.5, 1))
    camera = Camera()
    monkeypatch.setattr(presentation, "monotonic", lambda: camera.clock)
    controller = MonitorController()
    controller.mode, controller.camera = "camera", camera
    dialogs = Dialogs(camera, recipe)
    monitor = MonitorViewModel(controller, start_timer=False, dialogs=dialogs, output_root=tmp_path / "results")
    monitor.setSpecimenId("A-002")
    camera.send(255)
    monitor.poll()
    session = SimpleNamespace(
        monitor=monitor,
        camera=camera,
        controller=controller,
        dialogs=dialogs,
        recipe=recipe,
        root=tmp_path,
        selection=tmp_path / "counting.json",
    )
    save_recipe(session.selection, StoredRecipe("A-001", recipe, 32, 24))
    yield session
    worker = controller.worker or controller.retired_worker
    monitor.stopMonitoring()
    if worker is not None:
        worker.stop()
        assert worker.finished.wait(5)
    monitor.poll()
    camera.stop()
    monitor.dispose()


def complete_cycle(session):
    for _ in range(10):
        session.camera.send(255)
    session.camera.send(0)
    ready_frame = None
    for _ in range(10):
        frame = session.camera.send(255)
        if session.camera.trial.result.inspection_ready:
            ready_frame = frame
    return ready_frame or frame


def wait_result(session):
    worker = session.controller.worker
    result = worker.results.get(timeout=5)
    worker.results.put_nowait(result)
    session.monitor.poll()
    return result


def bind_model(session, scores, *, repeat_per_cycle=True):
    model = session.root / "model.xml"
    model.write_bytes(b"contract model")
    model.with_suffix(".bin").write_bytes(b"contract weights")
    path = session.root / "bound.json"
    save_inspection_recipe(
        path, StoredRecipe("A-001", session.recipe, 32, 24), model, Region(0.25, 0.25, 0.5, 0.5), 0.5
    )
    score_values = iter(score for score in scores for _ in range(3 if repeat_per_cycle else 1))

    def predict(image):
        score = next(score_values)
        raw = None
        if isinstance(score, tuple):
            score, raw = score
        return SimpleNamespace(
            pred_score=np.array([score], dtype=np.float32), anomaly_map=np.full((1, 1, 4, 4), score, dtype=np.float32),
            pre_clamp_score=np.array([raw], dtype=np.float32) if raw is not None else None,
        )

    session.monitor._worker_factory = lambda binding, recipe_path, folder, **kwargs: LiveInspection(
        binding, recipe_path, folder, loader=lambda _: SimpleNamespace(predict=predict), **kwargs
    )
    session.monitor.loadRecipe(str(path))
    return path


def test_latest_score_recovers_after_saturated_defect_without_restart(operation):
    vm = operation.monitor
    vm._failure_policy = FailurePolicy(10, "consecutive", "continue")
    bind_model(operation, [0.158, (1.0, 1.4), 0.178])
    operation.dialogs.details = SpecimenDetails(name="Test UUT", family="Test family")
    vm.startInspection()
    for expected, verdict in [("0.158", "Normal"), ("1.000", "Defect"), ("0.178", "Normal")]:
        complete_cycle(operation)
        wait_result(operation)
        assert vm.status["score"] == expected
        assert vm.status["verdictLabel"] == verdict
        if expected == "1.000":
            assert "before cap 1.400" in vm.status["scoreDetail"]
            assert vm.timeline.rows[-1]["pre_clamp_score"] == pytest.approx(1.4)
        else:
            assert vm.status["scoreDetail"] == ""
    assert operation.controller.camera.alive
    assert vm.timeline.rows[-1]["score"] == pytest.approx(.178)
    assert all(row["uut"] == "Test UUT" and row["family"] == "Test family" for row in vm.timeline.rows)


@pytest.mark.parametrize("action", ["continue", "stop"])
def test_failure_response_records_trigger_and_drains_on_stop(operation, action):
    vm = operation.monitor
    vm._failure_policy = FailurePolicy(2, "consecutive", action)
    bind_model(operation, [0.9, 0.9])
    vm.startInspection()
    setup = next((operation.root / "results").glob("run-*/run-*-setup.json"))
    assert json.loads(setup.read_text(encoding="utf-8"))["failure_policy"]["limit"] == 2
    complete_cycle(operation)
    wait_result(operation)
    assert operation.camera.trial is not None
    complete_cycle(operation)
    wait_result(operation)
    assert operation.controller.failure_counter.triggered
    assert operation.camera.alive
    assert (operation.camera.trial is None) == (action == "stop")
    trigger = next((operation.root / "results").glob("run-*/run-*-failure-policy.json"))
    assert json.loads(trigger.read_text(encoding="utf-8"))["cycle"] == 2


def test_loading_recipe_preserves_serial_and_requires_confirmation(operation):
    vm = operation.monitor
    vm.loadRecipe(str(operation.selection))
    assert vm.specimenId == "A-002"
    assert operation.controller.run_record is None
    assert operation.camera.trial is None
    operation.dialogs.cancel = True
    vm.startInspection()
    assert operation.dialogs.calls == 1
    assert operation.controller.run_record is None
    assert not (operation.root / "results").exists()
    operation.dialogs.cancel = False
    operation.dialogs.during = lambda: vm.startInspection()  # Repeated command while modal.
    vm.startInspection()
    assert operation.dialogs.calls == 2
    assert operation.controller.run_record.specimen_id == "A-002"
    record = operation.controller.run_record
    vm.startInspection()
    assert operation.dialogs.calls == 2 and operation.controller.run_record == record
    saved = next((operation.root / "results").glob("run-*/run-*-setup.json"))
    assert json.loads(saved.read_text())["setup"]["specimen_id"] == "A-002"
    assert not vm.status["canEditSpecimen"] and not vm.status["canLoadRecipe"]
    vm.setSpecimenId("changed-during-run")
    assert vm.specimenId == "A-002"
    complete_cycle(operation)
    vm.poll()
    assert vm.status["observed"] == 1 and vm.status["inspected"] == 0
    assert not vm.status["coverageWarning"]
    vm.stopMonitoring()
    assert operation.camera.alive and operation.camera.trial is None
    assert vm.status["runState"] == "Stopped"


def test_picker_cancellation_and_close_during_setup_preserve_session(operation):
    vm = operation.monitor
    vm.loadRecipe(str(operation.selection))
    original = operation.controller.loaded_recipe
    vm.chooseRecipe()
    assert operation.controller.loaded_recipe == original and vm.specimenId == "A-002"
    operation.dialogs.cancel = True
    checked = []

    def during():
        checked.append(vm.requestClose())
        assert not vm.status["canStart"] and not vm.status["canLoadRecipe"]

    operation.dialogs.during = during
    vm.startInspection()
    assert checked == [False]
    assert operation.camera.alive and not operation.controller.closing
    assert operation.controller.run_record is None


def test_duplicate_time_diagnostic_reaches_one_gui_event(operation):
    vm = operation.monitor
    vm.loadRecipe(str(operation.selection))
    vm.startInspection()
    frame = operation.camera.send(255)
    timing = "Camera timing: camera=0\nprevious=frame 1\ncurrent=frame 2"
    with pytest.raises(SynchronizationFault):
        operation.camera.trial.observe(replace(frame, frame_id=frame.frame_id + 1), timing_detail=lambda: timing)
    vm.poll()
    vm.poll()
    faults = [row for row in vm.events._rows if row["message"] == "Synchronization lost"]
    assert len(faults) == 1
    assert "Interval 0.000 ms" in faults[0]["detail"]
    assert faults[0]["detail"].endswith(timing)


def test_synchronization_fault_continues_in_place_and_stop_start_creates_a_run(operation):
    vm = operation.monitor
    vm.loadRecipe(str(operation.selection))
    vm.startInspection()
    original = operation.controller.run_record
    complete_cycle(operation)
    vm.poll()
    assert vm.status["observed"] == 1
    # A deterministic source gap faults synchronization without releasing the preview device.
    operation.camera.send(255)
    operation.camera.clock += 1
    with pytest.raises(SynchronizationFault):
        operation.camera.send(0)
    vm.poll()
    assert vm.status["canContinue"] and vm.status["fault"] and operation.camera.alive
    assert vm.status["synchronizationLost"]
    assert "Interval 1050.000 ms · Limit 200 ms" in vm.status["synchronizationDetail"]
    vm.poll()
    faults = [row for row in vm.events._rows if row["message"] == "Synchronization lost"]
    assert len(faults) == 1
    assert faults[0]["runId"] == original.run_id
    assert "timing gap" in faults[0]["detail"]
    assert vm.status["synchronizationDetail"] in faults[0]["detail"]
    started = next(row for row in vm.events._rows if row["message"] == "Monitoring started")
    assert "Cycle timeout" in started["detail"]
    calls = operation.dialogs.calls
    folder = operation.controller.run_output_folder
    vm.continueInspection()
    assert operation.dialogs.calls == calls
    assert operation.controller.run_record == original
    assert vm.status["observed"] == 1 and not vm.status["synchronizationLost"]
    operation.camera.send(255)
    vm.poll()
    assert any(row["message"] == "Synchronization recovered" for row in vm.events._rows)
    complete_cycle(operation)
    vm.poll()
    assert vm.status["observed"] == 2
    assert operation.controller.run_output_folder == folder

    vm.stopMonitoring()
    vm.startInspection()
    assert operation.dialogs.calls == calls + 1
    assert operation.controller.run_record.run_id != original.run_id
    assert operation.controller.run_output_folder != folder
    assert vm.status["observed"] == 0


@pytest.mark.parametrize("save_photos", [True, False], ids=["photos", "inspection"])
def test_continue_keeps_writes_and_cumulative_cycle_numbers_in_same_folder(operation, monkeypatch, save_photos):
    vm, controller, camera = operation.monitor, operation.controller, operation.camera
    if save_photos:
        vm.loadRecipe(str(operation.selection))
        operation.dialogs.save_cycle_photos = True
    else:
        bind_model(operation, [0.1, 0.9])
    vm.startInspection()
    original, folder = controller.run_record, controller.run_output_folder
    entered, release = Event(), Event()
    storage = photo_storage if save_photos else inspection_storage
    write = storage.atomic_bytes

    def hold_first_write(path, content):
        if folder in path.parents and not entered.is_set():
            entered.set()
            if not release.wait(5):
                raise OSError("Test did not release the evidence write")
        write(path, content)

    monkeypatch.setattr(storage, "atomic_bytes", hold_first_write)
    try:
        first = complete_cycle(operation)
        assert entered.wait(5)
        camera.clock += 1
        with pytest.raises(SynchronizationFault):
            camera.send(255)
        vm.poll()
        assert vm.status["showContinue"]
        calls = operation.dialogs.calls
        assert vm.status["canContinue"] is save_photos
        vm.continueInspection()
        assert vm.status["synchronizationLost"] is not save_photos
        assert operation.dialogs.calls == calls and controller.run_record == original
    finally:
        release.set()

    if not save_photos:
        wait_result(operation)
        assert vm.status["canContinue"]
        vm.continueInspection()
    assert controller.run_output_folder == folder
    second = complete_cycle(operation)
    if save_photos:
        deadline = monotonic() + 5
        while controller.cycle_photos.progress().saved < 2 and monotonic() < deadline:
            QTest.qWait(5)
        vm.poll()
    else:
        wait_result(operation)
    assert operation.dialogs.calls == calls and vm.status["observed"] == 2
    with (folder / "results-live.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [(row["run"], row["cycle"], row["frame"]) for row in rows] == [
        (original.run_id, "1", str(first.frame_id)),
        (original.run_id, "2", str(second.frame_id)),
    ]
    assert all((folder / row["evidence"]).is_file() for row in rows)


@pytest.mark.parametrize("failure", ["write", "source-change", "stale"])
def test_failed_start_never_attaches_or_reports_success(operation, monkeypatch, failure):
    vm = operation.monitor
    vm.loadRecipe(str(operation.selection))
    if failure == "write":

        def fail(*args, **kwargs):
            raise OSError("Injected setup storage failure")

        monkeypatch.setattr(coordination, "save_run_setup", fail)
    elif failure == "source-change":
        operation.dialogs.during = lambda: save_recipe(
            operation.selection, replace(load_recipe(operation.selection), specimen_id="tampered")
        )
    else:
        operation.controller.last_frame = replace(operation.controller.last_frame, received_at=monotonic() - 5)
    vm.startInspection()
    assert operation.controller.run_record is None and operation.camera.trial is None
    assert vm.status["fault"]
    assert vm.status["verdictTone"] == "neutral"
    assert vm.status["evidence"] != "Saved"


def test_exact_cycle_verdict_heatmap_evidence_and_latch_survive_later_normal(operation):
    vm = operation.monitor
    bind_model(operation, [0.9, 0.1])
    vm.startInspection()
    first = complete_cycle(operation)
    detection = wait_result(operation)
    assert vm.status["verdictTone"] == "defect" and vm.status["defects"] == 1
    assert vm.status["resultFrame"] == first.frame_id
    assert vm.status["evidence"] == "Saved"
    assert detection.evidence.is_file()
    overlay = vm.provider.requestImage(vm.roiSource.removeprefix("image://frames/"), QSize(), QSize())
    vm.setOverlayEnabled(False)
    raw = vm.provider.requestImage(vm.roiSource.removeprefix("image://frames/"), QSize(), QSize())
    assert raw.pixelColor(0, 0).red() == 255 and overlay.pixelColor(0, 0) != raw.pixelColor(0, 0)
    operation.camera.send(0)
    vm.poll()
    assert vm.status["resultFrame"] == first.frame_id
    for _ in range(10):
        frame = operation.camera.send(255)
        if operation.camera.trial.result.inspection_ready:
            second = frame
    wait_result(operation)
    assert vm.status["verdictTone"] == "normal" and vm.status["defects"] == 1
    assert vm.status["resultFrame"] == second.frame_id and vm.status["inspected"] == 2
    old_roi = vm.roiSource
    vm.stopMonitoring()
    worker = operation.controller.worker
    if worker is not None:
        assert worker.finished.wait(5)
        vm.poll()
    assert vm.roiSource == old_roi and operation.camera.alive
    vm.setSpecimenId("A-003")
    assert not vm.roiSource and vm.status["verdictTone"] == "neutral"
    assert vm.status["defects"] == 1 and operation.controller.run_record.specimen_id == "A-002"


def test_three_frame_votes_drive_cycle_verdict_and_evidence(operation):
    vm = operation.monitor
    bind_model(operation, [0.1, 0.2, 0.9, 0.9, 0.8, 0.1, 0.1, 0.2, 0.5], repeat_per_cycle=False)
    vm.startInspection()
    for expected_tone, expected_defects, representative_offset in (
        ("review", 0, 0),
        ("defect", 1, -2),
        ("normal", 1, -1),
    ):
        trigger = complete_cycle(operation)
        detection = wait_result(operation)
        assert vm.status["verdictTone"] == expected_tone
        assert vm.status["defects"] == expected_defects
        record = json.loads(detection.evidence.read_text(encoding="utf-8"))
        assert record["outcome"] == detection.verdict
        assert record["frame_id"] == trigger.frame_id
        assert record["representative_frame_id"] == trigger.frame_id + representative_offset
        assert vm.status["resultFrame"] == record["representative_frame_id"]
        vote_frames = [vote["frame_id"] for vote in record["frame_votes"]]
        assert vote_frames == list(range(trigger.frame_id - 2, trigger.frame_id + 1))
    assert vm.status["inspected"] == 3


@pytest.mark.parametrize("score", [0.1, 0.9])
def test_evidence_failure_never_gets_normal_or_success_color(operation, score, monkeypatch):
    vm = operation.monitor
    bind_model(operation, [score])
    vm.startInspection()

    def fail(*args, **kwargs):
        raise OSError("Injected disk failure")

    monkeypatch.setattr(operation.controller.worker, "_evidence", fail)
    complete_cycle(operation)
    wait_result(operation)
    assert vm.status["verdictTone"] == "neutral"
    assert vm.status["evidenceTone"] == "review"
    assert vm.status["defects"] == (1 if score > 0.5 else 0)
    assert vm.status["coverageWarning"] and "Evidence incomplete" in vm.status["fault"]


@pytest.mark.parametrize("accepted", [False, True])
def test_native_setup_is_transient_and_applies_only_after_confirmation(operation, monkeypatch, accepted):
    vm = operation.monitor
    vm.loadRecipe(str(operation.selection))
    vm._dialogs = None
    engine = create_engine(vm)
    root = engine.rootObjects()[0]
    calls = []
    # Retain an explicit compatibility regression for the native fallback bridge.
    vm._dialogs = native_dialogs.MonitorDialogs(root)

    def confirm(dialog):
        calls.append(dialog.windowHandle().transientParent() is root)
        assert root.screen().availableGeometry().contains(dialog.frameGeometry())
        assert dialog.specimen_id == "A-002"
        if accepted:
            dialog._confirmed.setChecked(True)
            dialog._save()
        return dialog.result()

    monkeypatch.setattr(native_dialogs.ReplaySettings, "exec", confirm)
    try:
        operation.camera.send(255)
        vm.poll()
        vm.startInspection()
        assert calls == [True]
        assert (operation.controller.run_record is not None) is accepted
    finally:
        vm.stopMonitoring()
        vm.dispose()
        root.close()
        shiboken6.delete(engine)


@pytest.mark.parametrize("light", [False, True])
def test_native_actions_use_existing_palette_and_remain_reachable(operation, light, tmp_path):
    vm = operation.monitor
    vm._light = light  # Render without changing the workstation's saved preference.
    vm.loadRecipe(str(operation.selection))
    engine = create_engine(vm)
    root = engine.rootObjects()[0]
    try:
        for width, height in ((960, 640), (1440, 900)):
            operation.camera.send(255)
            vm.poll()
            root.resize(width, height)
            QTest.mouseMove(root, QPoint(5, 5))
            QTest.qWait(100)
            start = root.findChild(QQuickItem, "startInspectionButton")
            stop = root.findChild(QQuickItem, "stopMonitoringButton")
            assert start.isEnabled() and not stop.isEnabled()
            start_color = (
                "startPressed" if start.property("down") else "startHover" if start.property("hovered") else "start"
            )
            assert start.property("background").property("color").name().upper() == colors(light)[start_color]
            assert stop.property("background").property("color").name().upper() == colors(light)["disabledSurface"]
            position = start.mapToItem(None, 0, 0)
            assert 0 <= position.y() and position.y() + start.height() <= root.height()
            start.forceActiveFocus(Qt.FocusReason.TabFocusReason)
            QTest.qWait(20)
            background = engine.newQObject(start).property("background")
            assert background.property("border").property("width").toInt() == 2
            assert root.grabWindow().save(str(tmp_path / f"operation-{light}-{width}.png"))
    finally:
        vm.dispose()
        root.close()
        shiboken6.delete(engine)


def test_auto_training_synchronization_does_not_require_or_replace_actual_serial(operation, monkeypatch):
    import rdt_monitor.collection_presentation as collection_ui

    monkeypatch.setattr(collection_ui, "monotonic", lambda: operation.camera.clock)
    operation.monitor.setSpecimenId("")
    operation.monitor.collection.editField("mode", "auto")
    operation.monitor.collection.useCameraFrame()
    operation.monitor.collection.setMarkerRegion(0, 0.0, 0.0, 0.25, 0.25)
    operation.monitor.collection.setMarkerRegion(1, 0.75, 0.75, 0.25, 0.25)
    assert operation.monitor.collection.status["canConfigure"], operation.monitor.collection.status
    operation.monitor.collection.configureSynchronization()
    assert operation.monitor.controller.run_record is not None
    assert operation.monitor.controller.run_record.specimen_id == "TRAINING-COLLECTION"
    assert operation.monitor.specimenId == ""
    assert operation.monitor.controller.worker is None
    assert operation.monitor.controller.camera.trial is not None


def test_missing_specimen_is_highlighted_only_when_inspection_can_start(operation):
    operation.monitor.setSpecimenId("")
    engine = create_engine(operation.monitor)
    root = engine.rootObjects()[0]
    try:
        field = root.findChild(QQuickItem, "specimenField")
        assert operation.monitor.status["canStart"]
        assert field.property("attention")
        operation.monitor.setSpecimenId("ACTUAL-001")
        assert not field.property("attention")
    finally:
        root.close()
        shiboken6.delete(engine)
