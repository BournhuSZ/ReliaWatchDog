# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""QML candidate collection/review and explicit separate-process training."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import replace
from math import isfinite
from pathlib import Path
from queue import Empty
from time import monotonic
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtCore import Property, QObject, QProcess, QProcessEnvironment, QTimer, Signal, Slot

from rdt_monitor.collection import (
    MAX_COLLECTION_SAMPLES,
    MIN_COLLECTION_SAMPLES,
    CandidateCollection,
    CollectionDocument,
    CollectionSettings,
    load_document,
    local_file,
    metadata_digest,
    save_document,
)
from rdt_monitor.detection import DetectionFailure, DetectionSettings, ImageImportWorker
from rdt_monitor.domain import SyncState
from rdt_monitor.recipe_organization import create_named_recipe
from rdt_monitor.recipes import RecipeProfile, SpecimenDetails, StoredRecipe, load_recipe, save_inspection_recipe
from rdt_monitor.replay import Region, fixture_recipe

if TYPE_CHECKING:
    from rdt_monitor.camera import CameraFrame, CameraPreview, MarkerTrial
    from rdt_monitor.dialogs import MonitorDialogs
    from rdt_monitor.presentation import FrameProvider, MonitorViewModel
    from rdt_monitor.replay import Image, ReplayRecipe


class CollectionModel(QObject):
    """Keep collection jobs and training separate from active detector selection.

    Args:
        owner (MonitorViewModel): Shared controller adapter, never a second camera consumer.
        provider (FrameProvider): Separate bounded ``collection`` image provider.
    """

    changed = Signal()
    inspectRequested = Signal()

    def __init__(self, owner: MonitorViewModel, provider: FrameProvider) -> None:
        super().__init__(owner)
        self.owner = owner
        self.provider = provider
        self.dialogs: MonitorDialogs | None = None
        checkout = Path(__file__).resolve().parents[4]
        training_python = checkout / ".venv/Scripts/python.exe"
        collection_base = checkout if (checkout / "application/rdt_monitor/pyproject.toml").is_file() else Path.cwd()
        self._values = dict(
            folder=str(collection_base / "datasets/rdt-candidates"),
            python=str(training_python if training_python.is_file() else Path(sys.executable)),
            mode="manual",
            target=30,
            threshold=0.5,
            margin=0.05,
            familyName="",
            uutFamily="",
            uutName="",
            uutArticle="",
            uutBatch="",
            notes="",
        )
        self._uut_family_edited = False
        self._source: Image | None = None
        self._region: Region | None = None
        self._marker_regions: list[Region | None] = [None, None]
        self._markers_confirmed = False
        self._marker_setup: StoredRecipe | None = None
        self._coordinates = [0.0] * 4
        self._collection: CandidateCollection | None = None
        self._document: CollectionDocument | None = None
        self._progress: CollectionDocument | None = None
        self._manifest: Path | None = None
        self._export: Path | None = None
        self._available_exports: list[dict[str, str]] = []
        self._digest = self._image_url = self._error = self._log = ""
        self._state = "Unqualified / no collected candidates"
        self._training_phase = "Not started"
        self._review_worker: ImageImportWorker | None = None
        self._reviewed: set[int] = set()
        self._index = 0
        self._crop = False
        self._displaying_commission_frame = False
        self._confirmed = False
        self._trial: MarkerTrial | None = None
        self._camera: CameraPreview | None = None
        self._manual_count = 0
        self._last_manual_frame = self._last_published_frame = -1
        self._closing = False
        self._result_path: Path | None = None
        self._training_result_ready = False
        self._training_cancel_requested = False
        self._saved_recipe_path: Path | None = None
        self._status = {}
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._training_finished)
        self.process.errorOccurred.connect(self._training_error)
        self._training_cleanup = QTimer(self)
        self._training_cleanup.setSingleShot(True)
        self._training_cleanup.setInterval(5000)
        self._training_cleanup.timeout.connect(self._stop_completed_training_process)
        self.refresh()

    @property
    def capture_active(self) -> bool:
        """Return whether capture/drain still owns a camera callback or writer."""
        return self._collection is not None

    @property
    def training(self) -> bool:
        """Return whether the training job still needs a result or a confirmed failure."""
        return not self._training_result_ready and self.process.state() != QProcess.ProcessState.NotRunning

    @Property("QVariantMap", notify=changed)
    def status(self) -> dict[str, object]:
        """Return current workflow gates and bounded presentation values."""
        return self._status.copy()

    def refresh(self) -> None:
        """Recompute command gates from source ownership and persisted review progress."""
        controller = self.owner.controller
        camera, frame = controller.camera, controller.last_frame
        trial = camera.trial if camera else None
        lost = trial is not None and trial.result is not None and trial.result.state == SyncState.LOST
        streaming = camera is not None and camera.alive and camera.status.state == "Streaming"
        fresh = frame is not None and 0 <= monotonic() - frame.received_at <= 1
        setup_open = bool(self.owner.status.get("setupOpen", False))
        busy = self.capture_active or self.training or self._review_worker is not None or self._closing or setup_open
        document = self._progress if self.capture_active else self._document
        count = len(document.records) if document else 0
        complete = self._document is not None and self._document.state in {"Awaiting confirmation", "Confirmed normal"}
        reviewed = complete and len(self._reviewed) == len(self._document.records) and self._review_worker is None
        manual = self._values["mode"] == "manual"
        robot_ready = trial is not None and not lost and not trial.paused and controller.run_record is not None
        ready = (
            streaming
            and controller.worker is None
            and controller.stopping_trial is None
            and not controller.disconnect_after_stop
            and (controller.retired_worker is None or controller.retired_worker.finished.is_set())
            and not controller.closing
            and (manual or robot_ready)
        )
        target = self._values["target"]
        try:
            target_number = float(target)
            valid_target = (
                target_number.is_integer() and MIN_COLLECTION_SAMPLES <= target_number <= MAX_COLLECTION_SAMPLES
            )
        except (ValueError, TypeError, OverflowError):
            valid_target = False
        blockers = []
        if not streaming:
            blockers.append("Connect and start the camera")
        elif not fresh:
            blockers.append("Wait for a fresh camera frame")
        if self._source is None:
            blockers.append("Choose Use camera frame / new draft")
        if self._region is None:
            blockers.append("Draw a training ROI on the image")
        if not valid_target:
            blockers.append(f"Set the target to {MIN_COLLECTION_SAMPLES}–{MAX_COLLECTION_SAMPLES} images")
        if not manual and trial is not None and trial.paused:
            blockers.append("Resume marker synchronization for robot movement")
        elif not manual and not robot_ready:
            if self._marker_regions[0] is None:
                blockers.append("Draw the Start marker")
            if self._marker_regions[1] is None:
                blockers.append("Draw the Position marker")
            blockers.append("Confirm counting-only marker synchronization for robot movement")
        if controller.worker is not None:
            blockers.append("Stop model-bound monitoring before collection")
        elif controller.stopping_trial is not None or controller.disconnect_after_stop:
            blockers.append("Wait for the previous run to finish")
        elif controller.retired_worker is not None and not controller.retired_worker.finished.is_set():
            blockers.append("Wait for the previous inspection worker to finish")
        if controller.closing or self._closing:
            blockers.append("Application is closing")
        if busy:
            blockers.append("Finish the current operation")
        if self._document is not None:
            blockers.append("Choose a new draft to start another collection")
        base = controller.loaded_recipe
        base_matches = bool(
            base
            and self._document
            and (base[0].image_width, base[0].image_height)
            == (self._document.settings.width, self._document.settings.height)
        )
        base_description = (
            (
                f"Loaded base: {base[1].name} · "
                + ("image size matches" if base_matches else "image size does not match collection")
            )
            if base
            else "No base recipe loaded. Choose an existing synchronization recipe."
        )
        commissioned_matches = bool(
            self._marker_setup
            and self._markers_confirmed
            and self._document
            and (self._marker_setup.image_width, self._marker_setup.image_height)
            == (self._document.settings.width, self._document.settings.height)
        )
        recipe_setup = (
            "Confirmed marker setup"
            if commissioned_matches
            else "Confirmed marker setup resolution does not match the collection"
            if self._marker_setup is not None and self._document is not None
            else (
                f"Loaded recipe: {base[1].name} · select its markers to use them"
                if base_matches
                else "Confirm markers on the Collection page or select an existing recipe"
            )
        )
        marker_issues = []
        if not streaming:
            marker_issues.append("Connect a camera")
        elif not fresh:
            marker_issues.append("Wait for a fresh camera frame")
        if self._source is None:
            marker_issues.append("Choose a camera frame")
        if self._marker_regions[0] is None:
            marker_issues.append("Draw the Start marker")
        if self._marker_regions[1] is None:
            marker_issues.append("Draw the Position marker")
        markers_distinct = not (
            all(region is not None for region in self._marker_regions)
            and self._marker_regions[0] == self._marker_regions[1]
        )
        if not markers_distinct:
            marker_issues.append("Start and Position markers must be different")
        if trial is not None and not lost:
            marker_issues.append("Stop the active synchronization before editing markers")
        if controller.worker is not None:
            marker_issues.append("Stop model-bound monitoring")
        if busy:
            marker_issues.append("Finish the current operation")
        training_issues = []
        if self._document is None:
            training_issues.append("Load or collect a complete sample set")
        elif not complete:
            training_issues.append("Complete the sample collection")
        elif not reviewed:
            training_issues.append(
                f"Review every sample ({len(self._reviewed)}/{len(self._document.records)} reviewed)"
            )
        elif not self._confirmed:
            training_issues.append("Confirm the specimen remained undamaged")
        if not str(self._values["python"]).strip():
            training_issues.append("Choose a training Python")
        if busy:
            training_issues.append("Finish the current operation")
        save_issues = []
        name_missing = not str(self._values["familyName"]).strip()
        article = str(self._values["uutArticle"]).strip()
        article_invalid = bool(article and not re.fullmatch(r"[0-9]{12}", article))
        try:
            threshold = float(self._values["threshold"])
            margin = float(self._values["margin"])
            threshold_invalid = not isfinite(threshold) or not 0 < threshold < 1
            margin_invalid = (
                not isfinite(margin)
                or margin < 0
                or (not threshold_invalid and (threshold - margin < 0 or threshold + margin > 1))
            )
        except (ValueError, TypeError, OverflowError):
            threshold_invalid = margin_invalid = True
        if self._export is None:
            save_issues.append("Train or select a model")
        if not commissioned_matches:
            save_issues.append(
                "Marker setup resolution does not match the collection; confirm matching markers"
                if self._marker_setup is not None and self._document is not None
                else "Confirm or select a matching marker setup"
            )
        if name_missing:
            save_issues.append("Enter an inspection recipe name")
        if article_invalid:
            save_issues.append("Article number must be 12 digits")
        if threshold_invalid:
            save_issues.append("Set a threshold between 0 and 1")
        if margin_invalid:
            save_issues.append("Set a valid review margin within the 0–1 range")
        if busy:
            save_issues.append("Finish the current operation")
        status = dict(
            markerIssues=marker_issues,
            trainingIssues=training_issues,
            saveIssues=save_issues,
            saveReady=not save_issues,
            targetValid=valid_target,
            targetMin=MIN_COLLECTION_SAMPLES,
            targetMax=MAX_COLLECTION_SAMPLES,
            recipeNameMissing=name_missing,
            articleInvalid=article_invalid,
            thresholdInvalid=threshold_invalid,
            marginInvalid=margin_invalid,
            recipeSetup=recipe_setup,
            canSaveComplete=bool(self._export is not None and not busy and commissioned_matches),
            matchingMarkers=commissioned_matches,
            markerRegions=[self._marker_rectangle(region) for region in self._marker_regions],
            markersReady=all(region is not None for region in self._marker_regions),
            markersConfirmed=self._markers_confirmed,
            markerEditable=not busy
            and streaming
            and fresh
            and self._source is not None
            and (trial is None or lost)
            and controller.worker is None,
            availableExports=self._available_exports.copy(),
            savedRecipe=str(self._saved_recipe_path or ""),
            canLoadSavedRecipe=bool(
                self._saved_recipe_path and not busy and self.owner.status.get("canLoadRecipe", False)
            ),
            trainingPhase=self._training_phase,
            baseDescription=base_description,
            canUseLoadedBase=bool(base_matches and self._export is not None and not busy),
            prerequisites="Ready to collect" if not blockers else "To collect: " + "; ".join(blockers),
            values=self._values.copy(),
            imageSource=self._image_url,
            region=[] if self._crop and self._document else self._sample_region(),
            coordinates=self._coordinates.copy(),
            state=self._state,
            error=self._error or (self._document.reason if self._document else ""),
            log=self._log,
            saved=count,
            hasCollection=self._document is not None,
            observed=trial.result.observed_cycles if trial is not None and trial.result is not None else 0,
            target=document.settings.target if document else self._values["target"],
            reviewed=len(self._reviewed),
            sample=self._index + 1 if self._document and self._document.records else 0,
            samples=len(self._document.records) if self._document else 0,
            sampleCycle=self._document.records[self._index].cycle if self._document and self._document.records else 0,
            sampleFrame=self._document.records[self._index].frame_id
            if self._document and self._document.records
            else -1,
            crop=self._crop,
            confirmed=self._confirmed,
            captureActive=self.capture_active,
            training=self.training,
            editable=not busy and self._document is None,
            roiEditable=(not busy and self._document is None)
            or (self.capture_active and not self._closing and not self._collection.finished.is_set()),
            canChoose=not busy,
            canUseFrame=not busy and streaming and fresh,
            canUseMarkerFrame=not busy
            and streaming
            and fresh
            and (trial is None or lost)
            and controller.worker is None,
            canConfigure=not busy
            and streaming
            and fresh
            and self._source is not None
            and all(region is not None for region in self._marker_regions)
            and markers_distinct
            and (trial is None or lost)
            and controller.worker is None,
            restart=bool(lost),
            canCollect=bool(
                ready
                and fresh
                and valid_target
                and not busy
                and self._document is None
                and self._source is not None
                and self._region is not None
            ),
            canCapture=bool(
                manual
                and not self._closing
                and not controller.closing
                and not setup_open
                and self.capture_active
                and self._region is not None
                and not self._collection.finished.is_set()
                and streaming
                and camera is self._camera
                and fresh
                and frame.frame_id > self._last_manual_frame
                and count == self._manual_count
                and count < document.settings.target
            ),
            canStop=self.capture_active and not self._collection.finished.is_set(),
            canReview=bool(self._document and self._document.records and not busy),
            canConfirm=bool(reviewed and not busy),
            canTrain=bool(
                reviewed
                and not busy
                and self.process.state() == QProcess.ProcessState.NotRunning
                and self._confirmed
                and str(self._values["python"]).strip()
            ),
            canExport=self._export is not None and not busy,
            canLoadExport=self._document is not None and not busy,
            manifest=str(self._manifest or ""),
            export=str(self._export or ""),
            identity=f"Collection {document.settings.run_id} · {document.settings.cycle_mode}"
            if document
            else "Training collection · Specimen ID not required",
            sourceStatus="Camera unavailable"
            if not streaming
            else "Synchronization lost / restart required"
            if lost
            else "Fresh camera frame"
            if fresh
            else "Waiting for a fresh frame",
        )
        if status != self._status:
            self._status = status
            self.changed.emit()

    @staticmethod
    def _marker_rectangle(region: Region | None) -> list[float]:
        return [region.left, region.top, region.width, region.height] if region else []

    def record_marker_setup(self, setup: StoredRecipe) -> None:
        """Retain the explicitly confirmed marker snapshot for the final recipe."""
        marker_setup = replace(setup, detector=None)
        if self._manifest is not None and self._document is not None:
            self._save_collection_markers(self._manifest, marker_setup)
        self._saved_recipe_path = None
        self._apply_marker_setup(marker_setup)
        self.refresh()

    def _save_collection_markers(self, manifest: Path, setup: StoredRecipe) -> None:
        document = load_document(manifest, expected_sha256=self._digest)
        if (setup.image_width, setup.image_height) != (document.settings.width, document.settings.height):
            raise ValueError("Marker setup image size does not match the training collection")
        records = document.records
        if document.schema_version == 1:
            records = tuple(replace(record, region=document.settings.region) for record in records)
        document = replace(document, records=records, marker_setup=setup, schema_version=3)
        save_document(manifest.parent, document, filename=manifest.name)
        self._digest = metadata_digest(manifest)
        self._document = document

    def _apply_marker_setup(self, setup: StoredRecipe) -> None:
        self._marker_setup = setup
        self._marker_regions = [setup.recipe.marker, setup.recipe.position]
        self._markers_confirmed = True
        for key, value in (
            ("uutFamily", setup.specimen.family),
            ("uutName", setup.specimen.name),
            ("uutArticle", setup.specimen.article_number),
            ("uutBatch", setup.specimen.batch),
        ):
            if key != "uutFamily" or not self._uut_family_edited:
                self._values[key] = value

    def commissioning_frame(self) -> CameraFrame | None:
        """Use the frozen image on which the operator drew the marker regions."""
        frame = self.owner.controller.last_frame
        if frame is None or self._source is None:
            return None
        return replace(frame, image=self._source.copy())

    def marker_recipe(self) -> ReplayRecipe | None:
        """Return explicitly drawn marker geometry for frozen-frame confirmation."""
        if any(region is None for region in self._marker_regions):
            return None
        return replace(fixture_recipe(), marker=self._marker_regions[0], position=self._marker_regions[1])

    @Slot(int, float, float, float, float)
    def setMarkerRegion(self, role: int, left: float, top: float, width: float, height: float) -> None:
        """Set a proposed marker on the frozen collection frame before commissioning."""
        self.refresh()
        if not self._status["markerEditable"] or role not in (0, 1):
            return
        try:
            region = Region(left, top, width, height)
            region.pixels(self._source)
            self._marker_regions[role] = region
            self._saved_recipe_path = None
            self._markers_confirmed = False
            self._marker_setup = None
            self._error = ""
            self._state = "Marker regions drawn · confirm synchronization before use"
        except ValueError as error:
            self._error = str(error)
        self.refresh()

    def _sample_region(self) -> list[float]:
        if self._document and self._document.records:
            region = self._document.records[self._index].region or self._document.settings.region
            return [region.left, region.top, region.width, region.height]
        return self._rectangle()

    def _rectangle(self) -> list[float]:
        region = self._region
        return [region.left, region.top, region.width, region.height] if region else []

    def _fail(self, reason: str) -> None:
        self._error = reason[:2000]
        self.refresh()

    def _publish(self, image: Image) -> None:
        self._image_url = self.provider.publish("preview", image).replace("image://frames/", "image://collection/")

    @Slot(str, "QVariant")
    def editField(self, name: str, value: object) -> None:
        """Edit idle inputs; capture protocol/ROI are immutable after collection begins."""
        self.refresh()
        if not self._status["canChoose"] or name not in self._values:
            return
        if self._document is not None and name in {"mode", "target", "folder"}:
            return
        if self._values[name] != value:
            self._saved_recipe_path = None
        if name == "uutFamily":
            self._uut_family_edited = True
        self._values[name] = value
        self._confirmed = False
        self.refresh()

    @Slot()
    def chooseFolder(self) -> None:
        """Choose explicit candidate storage without starting collection."""
        if self.status["canChoose"] and self.dialogs:
            path = self.dialogs.choose_collection_folder(str(self._values["folder"]))
            if path:
                self.editField("folder", str(path))

    @Slot()
    def choosePython(self) -> None:
        """Select the trusted separate training interpreter."""
        if self.status["canChoose"] and self.dialogs:
            path = self.dialogs.choose_training_python(str(self._values["python"]))
            if path:
                self.editField("python", str(path))

    @Slot()
    def configureSynchronization(self) -> None:
        """Confirm markers for either movement mode; robot mode starts counting only."""
        self.refresh()
        if not self._status["canConfigure"]:
            return
        if self._document is not None and self._source.shape[:2] != (
            self._document.settings.height, self._document.settings.width
        ):
            self._fail("Marker setup image size does not match the training collection")
            return
        if self._values["mode"] == "auto" and self._document is None:
            self.owner.startTrainingSynchronization()
            trial = self.owner.controller.camera.trial if self.owner.controller.camera else None
            if trial is not None:
                self._marker_regions = [trial.recipe.marker, trial.recipe.position]
                self._markers_confirmed = True
        else:
            self.owner.reviewTrainingMarkers()
        self.refresh()

    @Slot()
    def useCameraFrameForMarkers(self) -> None:
        """Freeze a frame for marker commissioning without discarding a loaded collection or export."""
        self.refresh()
        if not self._status["canUseMarkerFrame"] or self._document is None:
            return
        self._source = self.owner.controller.last_frame.image.copy()
        self._crop = False
        self._displaying_commission_frame = True
        self._marker_regions = [None, None]
        self._markers_confirmed = False
        self._marker_setup = None
        self._saved_recipe_path = None
        self._error = ""
        self._state = "Frozen camera frame · draw both markers for this recipe"
        self._publish(self._source)
        self.refresh()

    @Slot()
    def useCameraFrame(self) -> None:
        """Start a new draft from one fresh frame; never auto-label it undamaged."""
        self.refresh()
        if not self._status["canUseFrame"]:
            return
        self._source = self.owner.controller.last_frame.image.copy()
        self._document = self._manifest = self._export = None
        self._uut_family_edited = False
        self._available_exports = []
        self._saved_recipe_path = None
        self._region = None
        trial = self.owner.controller.camera.trial
        if trial is not None and (trial.result is None or trial.result.state != SyncState.LOST):
            if self._marker_setup is not None and self._marker_setup.recipe != trial.recipe:
                self._marker_setup = None
            self._marker_regions = [trial.recipe.marker, trial.recipe.position]
            self._markers_confirmed = True
        else:
            self._marker_regions = [None, None]
            self._markers_confirmed = False
            self._marker_setup = None
        self._coordinates = [0.0] * 4
        self._reviewed.clear()
        self._confirmed = False
        self._crop = False
        self._error = ""
        self._state = "Unqualified / choose a training ROI"
        self._publish(self._source)
        self.refresh()

    @Slot(float, float, float, float)
    def setRegion(self, left: float, top: float, width: float, height: float) -> None:
        """Set the ROI for future captures without changing saved samples."""
        self.refresh()
        if not self._status["roiEditable"]:
            return
        previous = self._region
        self._coordinates = [left, top, width, height]
        self._confirmed = False
        try:
            region = Region(left, top, width, height)
            if self._source is not None:
                region.pixels(self._source)
            if self.capture_active:
                self._collection.set_region(region)
            self._region = region
            self._saved_recipe_path = None
            self._error = ""
            self._state = "Unqualified / training ROI selected"
        except ValueError as error:
            self._region = previous if self.capture_active else None
            if self.capture_active:
                self._coordinates = self._rectangle()
            self._error = str(error)
        self.refresh()

    @Slot()
    def collect(self) -> None:
        """Attach the existing bounded writer only after explicit source/ROI validation."""
        self.refresh()
        if not self._status["canCollect"]:
            self._fail(self._status["prerequisites"])
            return
        controller = self.owner.controller
        camera, run = controller.camera, controller.run_record
        try:
            target = float(self._values["target"])
            if not target.is_integer():
                raise ValueError(f"Collect {MIN_COLLECTION_SAMPLES}–{MAX_COLLECTION_SAMPLES} whole images")
            manual = self._values["mode"] == "manual"
            settings = CollectionSettings(
                "" if manual or run.specimen_id == "TRAINING-COLLECTION" else run.specimen_id,
                uuid4().hex if manual else run.run_id,
                "manual-capture-v1" if manual else run.recipe_version,
                self._region,
                self._source.shape[1],
                self._source.shape[0],
                int(target),
                cycle_mode=self._values["mode"],
            )
            marker_setup = self._marker_setup if self._markers_confirmed else None
            if not manual and marker_setup is not None and marker_setup.recipe != camera.trial.recipe:
                marker_setup = None
            writer = CandidateCollection(Path(str(self._values["folder"])), settings, marker_setup=marker_setup)
            self._progress = writer.document
            writer.start()
            self._collection = writer
            self._camera = camera
            self._trial = None if manual else camera.trial
            self._manual_count = 0
            self._last_manual_frame = -1
            self._reviewed.clear()
            self._confirmed = False
            self._export = None
            self._error = ""
            if self._trial is not None:
                self._trial.set_cycle_capture(self._collection.capture)
            self._state = "Collecting unreviewed candidates / no automatic training"
        except (OSError, ValueError, RuntimeError) as error:
            if self._collection is not None:
                self._collection.interrupt(str(error))
            self._fail(str(error))
        self.refresh()

    @Slot()
    def captureCycle(self) -> None:
        """Capture one manually requested sample from a distinct fresh frame."""
        self.refresh()
        if not self._status["canCapture"]:
            self._fail("Wait for a fresh distinct frame and the previous sample to finish saving.")
            return
        frame = self.owner.controller.last_frame
        if self._collection.capture_manual(frame.image, frame.frame_id, frame.received_at):
            self._manual_count += 1
            self._last_manual_frame = frame.frame_id
            self._error = ""
        self.refresh()

    @Slot()
    def stopCollection(self) -> None:
        """Interrupt collection explicitly; incomplete candidates cannot train."""
        if self._collection is not None:
            self._collection.interrupt("Collection stopped by user before target")
        self.refresh()

    @Slot()
    def chooseCollection(self) -> None:
        """Choose persisted candidates; cancellation leaves review unchanged."""
        self.refresh()
        if self._status["canChoose"] and self.dialogs:
            path = self.dialogs.choose_collection(str(self._values["folder"]))
            if path:
                self.loadCollection(str(path))

    @Slot(str)
    def loadCollection(self, filename: str) -> None:
        """Load a bounded manifest and require this session's complete image review."""
        self.refresh()
        if not self._status["canChoose"]:
            return
        self._document = self._manifest = self._export = None
        self._uut_family_edited = False
        self._available_exports = []
        self._saved_recipe_path = None
        self._marker_setup = None
        self._markers_confirmed = False
        self._marker_regions = [None, None]
        self._source = self._region = None
        self._coordinates = [0.0] * 4
        self._confirmed = False
        self._reviewed.clear()
        self._error = ""
        self.provider.clear()
        self._image_url = ""
        try:
            path = Path(filename)
            digest = metadata_digest(path)
            document = load_document(path, expected_sha256=digest)
            self._document, self._manifest, self._digest = document, path, digest
            self._available_exports = self._find_collection_exports()
            self._region = document.settings.region
            self._coordinates = self._rectangle()
            self._values.update(
                mode=document.settings.cycle_mode, target=document.settings.target, folder=str(path.parent.parent)
            )
            if document.marker_setup is not None:
                self._apply_marker_setup(document.marker_setup)
            self._index = 0
            self._state = f"Unqualified / {document.state}"
            self._error = document.reason
            if document.records:
                self._review_sample()
        except (OSError, ValueError) as error:
            self._state = "Unknown / collection unavailable"
            self._error = str(error)
        self.refresh()

    @Slot()
    def showReview(self) -> None:
        """Restore the selected saved sample after a commissioning frame was shown."""
        if self._displaying_commission_frame and self._document is not None:
            self._review_sample()
            self.refresh()

    def _review_sample(self) -> None:
        if self._document is None or self._manifest is None or self._review_worker is not None:
            return
        if not 0 <= self._index < len(self._document.records):
            return
        record = self._document.records[self._index]
        self._displaying_commission_frame = False
        self._confirmed = False
        self._reviewed.discard(self._index)
        self._error = ""
        self._image_url = ""
        self.provider.clear()
        try:
            self._review_worker = ImageImportWorker(
                local_file(self._manifest.parent, record.crop_file if self._crop else record.source_file),
                expected_sha256=record.crop_sha256 if self._crop else record.source_sha256,
            )
            self._review_worker.start()
        except (OSError, ValueError, RuntimeError) as error:
            self._review_worker = None
            self._error = str(error)

    @Slot(int)
    def selectSample(self, number: int) -> None:
        """Review one source/crop without counting an image before decoding succeeds."""
        self.refresh()
        if self._status["canReview"] and 1 <= number <= len(self._document.records):
            self._index = number - 1
            self._review_sample()
            self.refresh()

    @Slot(bool)
    def setCrop(self, crop: bool) -> None:
        """Switch exact source/crop views and invalidate undamaged confirmation."""
        self.refresh()
        if self._status["canReview"] and self._crop != crop:
            self._crop = crop
            self._review_sample()
            self.refresh()

    @Slot(bool)
    def setConfirmed(self, confirmed: bool) -> None:
        """Accept only an explicit declaration after every candidate was reviewed."""
        self.refresh()
        self._confirmed = bool(confirmed and self._status["canConfirm"])
        self.refresh()

    @Slot()
    def train(self) -> None:
        """Request training explicitly through the existing integrity-checking CLI."""
        self.refresh()
        if not self._status["canTrain"]:
            self._fail("Review every candidate, confirm undamaged and select the training Python before Train.")
            return
        self._export = None
        try:
            if metadata_digest(self._manifest) != self._digest:
                raise ValueError("Collection metadata changed; reload and review it again")
            self._result_path = local_file(self._manifest.parent, f"result-{uuid4().hex}.json")
            self._training_result_ready = False
            self._training_cancel_requested = False
            environment = QProcessEnvironment.systemEnvironment()
            environment.insert(
                "PYTHONPATH", str(Path(__file__).resolve().parents[1]) + os.pathsep + environment.value("PYTHONPATH")
            )
            environment.insert("PYTHONUNBUFFERED", "1")
            environment.insert("PYTHONIOENCODING", "utf-8:backslashreplace")
            environment.insert("PYTHONUTF8", "1")
            self.process.setProcessEnvironment(environment)
            self._log = self._error = ""
            self._state = "Training requested / verifying candidates; no live model change"
            self._training_phase = "Starting training process"
            self._launch_training(
                str(self._values["python"]),
                [
                    "-m",
                    "rdt_monitor.training",
                    "--collection",
                    str(self._manifest),
                    "--sha256",
                    self._digest,
                    "--confirm-undamaged",
                    "--result",
                    str(self._result_path),
                ],
            )
        except (OSError, ValueError) as error:
            self._fail(str(error))
        self.refresh()

    def _launch_training(self, program: str, arguments: list[str]) -> None:
        self.process.start(program, arguments)

    @Slot()
    def cancelTraining(self) -> None:
        """Cancel the separate child process without activating an export."""
        if self.training:
            self._training_cancel_requested = True
            self._state = "Cancelling training / no live model change"
            self._training_phase = "Cancelling"
            self.process.kill()
        self.refresh()

    def _read_output(self) -> None:
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        self._log = (self._log + output[-12000:])[-60000:]
        if self._training_result_ready or self._training_cancel_requested:
            self.refresh()
            return
        for phase in (
            "Verifying reviewed images",
            "Preparing training data",
            "Starting training backend",
            "Fitting PatchCore baseline",
            "Exporting OpenVINO model",
            "Checking exported model",
        ):
            if "RDT_TRAINING_STAGE:" + phase in self._log:
                self._training_phase = phase
        self.refresh()

    def _training_error(self, error: QProcess.ProcessError) -> None:
        if self._training_result_ready:
            return
        self._state = "Unknown / training unavailable"
        self._training_phase = "Training unavailable"
        self._confirmed = False
        self._fail(f"Training process unavailable: {self.process.errorString()}")

    def _training_finished(self, code: int, status: QProcess.ExitStatus) -> None:
        self._training_cleanup.stop()
        self._read_output()
        if self._training_result_ready:
            return
        self._confirmed = False
        try:
            if self._training_cancel_requested:
                raise ValueError("Training failed or was cancelled; inspect the log")
            self._accept_training_result()
            return
        except (OSError, ValueError, TypeError, UnicodeError, RuntimeError) as error:
            self._state = "Unknown / training failed or cancelled; no model activated"
            self._training_phase = "Training failed or cancelled"
            if not self._training_cancel_requested and "[WinError 206]" in self._log:
                self._error = "Windows training path is too long. Load the reviewed collection from a shorter folder."
            else:
                self._error = (
                    "Training failed or was cancelled; inspect the log"
                    if code != 0 or status != QProcess.ExitStatus.NormalExit
                    else str(error)
                )
        self._refresh_training_digest()
        self.refresh()

    def _accept_training_result(self) -> None:
        if self._result_path is None or self._manifest is None:
            raise ValueError("Training result was not recorded")
        root = self._manifest.parent.resolve()
        result_path = local_file(root, self._result_path.name)
        with result_path.open("rb") as stream:
            content = stream.read(8193)
        if len(content) > 8192:
            raise ValueError("Training result metadata is too large")
        raw = json.loads(content)
        if (
            not isinstance(raw, dict)
            or set(raw) != {"model", "qualified"}
            or raw["qualified"] is not False
            or not isinstance(raw["model"], str)
            or Path(raw["model"]).is_absolute()
        ):
            raise ValueError("Training result metadata is invalid")
        self._select_export((root / raw["model"]).resolve())
        self._training_result_ready = True
        self._confirmed = False
        self._available_exports = self._find_collection_exports()
        self._state = "Unqualified export ready / defect accuracy not validated"
        self._training_phase = "Export ready · unqualified"
        self._error = ""
        self._refresh_training_digest()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self._training_cleanup.start()
        self.refresh()

    def _poll_training_result(self) -> None:
        if not self.training or self._training_cancel_requested or self._result_path is None:
            return
        try:
            if self._result_path.is_file():
                self._accept_training_result()
        except (OSError, ValueError, TypeError, UnicodeError, RuntimeError):
            # A valid atomic result can be picked up on the next poll. The exit
            # handler reports any invalid or missing result when the child ends.
            return

    def _stop_completed_training_process(self) -> None:
        if self._training_result_ready and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()

    def _refresh_training_digest(self) -> None:
        if self._manifest is not None:
            try:
                self._digest = metadata_digest(self._manifest)
            except (OSError, ValueError):
                self._digest = ""

    def _find_collection_exports(self) -> list[dict[str, str]]:
        """Find completed unqualified result records without loading or running a model."""
        if self._manifest is None:
            return []
        root = self._manifest.parent.resolve()
        found: dict[str, dict[str, str]] = {}
        try:
            results = sorted(root.glob("result-*.json"))[:200]
            for result in results:
                try:
                    if result.is_symlink() or not result.is_file():
                        continue
                    with result.open("rb") as stream:
                        raw = json.loads(stream.read(8193))
                    if not isinstance(raw, dict) or set(raw) != {"model", "qualified"} or raw["qualified"] is not False:
                        continue
                    if not isinstance(raw["model"], str):
                        continue
                    candidate = (root / raw["model"]).resolve()
                    if not candidate.is_relative_to(root) or candidate.suffix.lower() != ".xml":
                        continue
                    if not candidate.is_file() or not candidate.with_suffix(".bin").is_file():
                        continue
                    relative = candidate.relative_to(root)
                    label = f"{relative.parts[0]} · {candidate.name}"
                    found[str(candidate)] = {"label": label, "path": str(candidate)}
                except (OSError, ValueError, TypeError, UnicodeError):
                    continue
        except OSError:
            return []
        return sorted(found.values(), key=lambda row: row["label"].casefold())

    def _select_export(self, model: Path) -> None:
        if (
            self._manifest is None
            or self._document is None
            or not model.is_relative_to(self._manifest.parent.resolve())
        ):
            raise ValueError("Select a model from a training job inside this collection")
        DetectionSettings(model, self._document.settings.region, 0.5)
        if model.suffix.lower() != ".xml":
            raise ValueError("Select an OpenVINO XML export with matching BIN")
        self._export = model
        self._saved_recipe_path = None

    @Slot()
    def chooseExport(self) -> None:
        """Explicitly select a persisted training export from this collection."""
        self.refresh()
        if self._status["canLoadExport"] and self.dialogs:
            path = self.dialogs.choose_training_export(str(self._manifest.parent))
            if path:
                self.loadExport(str(path))

    @Slot(str)
    def loadExport(self, path: str) -> None:
        """Validate export confinement before making it available for offline inspection."""
        self.refresh()
        if not self._status["canLoadExport"]:
            return
        self._export = None
        try:
            self._select_export(Path(path).resolve())
            self._state = "Unqualified export selected / save a recipe to use it"
            self._training_phase = "Existing export selected · unqualified"
            self._error = ""
        except (OSError, ValueError) as error:
            self._error = str(error)
        self.refresh()

    @Slot()
    def inspectExport(self) -> None:
        """Open the independent offline tool with the selected export, never live activation."""
        self.refresh()
        if self._status["canExport"]:
            if self.owner.offline.status["busy"]:
                self._fail("Offline inspection is busy; wait before opening this export.")
                return
            self.owner.offline.loadModel(str(self._export))
            self.inspectRequested.emit()

    @Slot()
    def useLoadedMarkerSetup(self) -> None:
        """Explicitly reuse markers from the loaded, size-matched recipe."""
        self.refresh()
        if not self._status["canUseLoadedBase"]:
            return
        try:
            stored, path = self.owner.controller.loaded_recipe
            if load_recipe(path) != stored:
                raise ValueError("Loaded recipe changed; reload it before selecting its markers")
            self.record_marker_setup(stored)
            self._error = ""
        except (OSError, ValueError, TypeError) as error:
            self._error = f"Marker setup not selected: {error}"
        self.refresh()

    @Slot()
    def chooseExistingMarkerSetup(self) -> None:
        """Reuse marker settings from an existing recipe as an optional starting point."""
        self.refresh()
        if not self._status["canExport"] or self.dialogs is None:
            return
        source = self.dialogs.choose_synchronization_recipe()
        if source is None:
            return
        try:
            stored = load_recipe(Path(source))
            settings = self._document.settings
            if (stored.image_width, stored.image_height) != (settings.width, settings.height):
                raise ValueError("Recipe image size does not match the training collection")
            self.record_marker_setup(stored)
            self._error = ""
        except (OSError, ValueError, TypeError) as error:
            self._error = f"Marker setup not selected: {error}"
        self.refresh()

    @Slot()
    def chooseCompleteRecipe(self) -> None:
        """Save one final inspection recipe from confirmed markers and trained model."""
        self.refresh()
        if not self._status["saveReady"] or self.dialogs is None:
            return
        target = self.dialogs.choose_recipe_folder(str(self.owner.recipeLibrary.directory))
        if target:
            self._save_complete_recipe(str(target), organized=True)

    @Slot(str)
    def saveCompleteRecipe(self, target: str) -> None:
        """Assemble and save an inspection recipe without activating it."""
        self._save_complete_recipe(target, organized=False)

    def _save_complete_recipe(self, target: str, *, organized: bool) -> None:
        self.refresh()
        if not self._status["saveReady"]:
            self._fail("To save: " + "; ".join(self._status["saveIssues"]))
            return
        try:
            settings = self._document.settings
            base = self._marker_setup
            if base is None or not self._markers_confirmed:
                raise ValueError("Confirm or explicitly select marker settings before saving")
            if (base.image_width, base.image_height) != (settings.width, settings.height):
                raise ValueError("Marker setup image size does not match the training collection")
            details = SpecimenDetails(
                str(self._values["uutName"]).strip() or base.specimen.name,
                str(self._values["uutBatch"]).strip() or base.specimen.batch,
                str(self._values["uutFamily"]).strip() or base.specimen.family,
                str(self._values["uutArticle"]).strip() or base.specimen.article_number,
            )
            profile = RecipeProfile(
                base.profile.family_id if base.profile else uuid4().hex,
                uuid4().hex,
                str(self._values["familyName"]).strip(),
                str(self._values["notes"]).strip(),
            )
            stored = replace(base, specimen=details, profile=profile)
            if organized:
                destination = create_named_recipe(
                    Path(target),
                    stored,
                    model=self._export,
                    region=settings.region,
                    threshold=float(self._values["threshold"]),
                    review_margin=float(self._values["margin"]),
                )
            else:
                destination = Path(target)
                save_inspection_recipe(
                    destination,
                    stored,
                    self._export,
                    settings.region,
                    float(self._values["threshold"]),
                    float(self._values["margin"]),
                )
            self._error = ""
            self._saved_recipe_path = destination.resolve()
            self.owner.recipeLibrary.setDirectory(str(Path(target) if organized else self._saved_recipe_path.parent))
            self._state = f"Inspection recipe saved: {destination} · load it to start detection"
            self.owner.events.append("Inspection recipe saved", str(destination))
        except (OSError, ValueError, TypeError) as error:
            self._error = f"Inspection recipe not saved: {error}"
        self.refresh()

    @Slot(result=bool)
    def loadSavedRecipe(self) -> bool:
        """Load the explicitly saved final recipe without starting monitoring."""
        self.refresh()
        if not self._status["canLoadSavedRecipe"]:
            return False
        return self.owner.loadRecipe(str(self._saved_recipe_path))

    @Slot()
    def chooseInspectionRecipe(self) -> None:
        """Choose a synchronization source and new destination for explicit model binding."""
        self.refresh()
        if self._status["canExport"] and self.dialogs:
            source = self.dialogs.choose_synchronization_recipe()
            if source:
                target = self.dialogs.choose_recipe_revision()
                if target:
                    self.saveInspectionRecipe(str(source), str(target))

    @Slot()
    def saveUsingLoadedRecipe(self) -> None:
        """Use the explicitly loaded, size-matched recipe as the synchronization base."""
        self.refresh()
        if not self._status["canUseLoadedBase"] or self.dialogs is None:
            return
        selected = self.owner.controller.loaded_recipe
        target = self.dialogs.choose_recipe_revision()
        if target:
            try:
                if self.owner.controller.loaded_recipe != selected or load_recipe(selected[1]) != selected[0]:
                    raise ValueError("Loaded base recipe changed; reload it before saving")
                self.saveInspectionRecipe(str(selected[1]), str(target))
            except (OSError, ValueError) as error:
                self._error = f"Inspection recipe not saved: {error}"
                self.refresh()

    @Slot(str, str)
    def saveInspectionRecipe(self, source: str, target: str) -> None:
        """Bind a new family recipe without loading it into the active monitor."""
        self.refresh()
        if not self._status["canExport"]:
            return
        try:
            stored = load_recipe(Path(source))
            settings = self._document.settings
            if (stored.image_width, stored.image_height) != (settings.width, settings.height):
                raise ValueError("Synchronization recipe dimensions do not match the training collection")
            profile = RecipeProfile(
                stored.profile.family_id if stored.profile else uuid4().hex,
                uuid4().hex,
                str(self._values["familyName"]).strip(),
                str(self._values["notes"]).strip(),
            )
            save_inspection_recipe(
                Path(target),
                replace(stored, specimen_id=settings.specimen_id or stored.specimen_id, profile=profile),
                self._export,
                settings.region,
                float(self._values["threshold"]),
                float(self._values["margin"]),
            )
            self._error = f"Inspection recipe saved: {target}. Stop, Load recipe, then Start to use it."
        except (OSError, ValueError) as error:
            self._error = f"Inspection recipe not saved: {error}"
        self.refresh()

    def poll(self) -> None:
        """Advance bounded writer/review state without dequeuing camera events or blocking."""
        self._poll_training_result()
        if self._collection is not None:
            controller = self.owner.controller
            camera, run = controller.camera, controller.run_record
            progress = self._collection.try_document()
            if progress is not None:
                self._progress = progress
            automatic = self._progress.settings.cycle_mode == "auto"
            lost = (
                self._trial is not None
                and self._trial.result is not None
                and self._trial.result.state == SyncState.LOST
            )
            if (
                controller.closing
                or camera is not self._camera
                or camera is None
                or camera.status.state != "Streaming"
                or controller.disconnect_after_stop
                or (
                    automatic
                    and (
                        camera.trial is not self._trial
                        or run is None
                        or run.run_id != self._progress.settings.run_id
                        or lost
                    )
                )
            ):
                self._collection.interrupt("Camera/synchronization coverage ended during candidate collection")
            progress = self._progress
            self._state = (
                f"Unqualified / {progress.state} / {len(progress.records)} of {progress.settings.target} saved"
            )
            frame = controller.last_frame
            if frame is not None and frame.frame_id != self._last_published_frame:
                self._publish(frame.image)
                self._last_published_frame = frame.frame_id
            if self._collection.finished.is_set():
                folder = self._collection.folder
                if self._trial is not None:
                    self._trial.set_cycle_capture(None)
                self._trial = self._camera = None
                self._collection = None
                if not self._closing:
                    self.loadCollection(str(folder / "collection.json"))
        worker = self._review_worker
        if worker is not None:
            try:
                image = worker.results.get_nowait()
            except Empty:
                if worker.alive:
                    self.refresh()
                    return
                try:
                    image = worker.results.get_nowait()
                except Empty:
                    image = DetectionFailure("Candidate import ended without a result")
            self._review_worker = None
            if not self._closing:
                if isinstance(image, DetectionFailure):
                    self._error = image.reason[:2000]
                else:
                    self._publish(image)
                    self._reviewed.add(self._index)
        self.refresh()

    def request_close(self) -> None:
        """Bar new work and drain candidate capture using the controller's close budget."""
        self._closing = True
        self.stopCollection()

    def dispose(self) -> None:
        """Stop callbacks/jobs before the engine is destroyed."""
        self.request_close()
        self.cancelTraining()
        self._training_cleanup.stop()
        self._stop_completed_training_process()
        self.provider.clear()
