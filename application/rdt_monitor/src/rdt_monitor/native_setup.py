# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Native marker setup shared by the QML monitor."""

from dataclasses import replace
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
from PySide6.QtCore import (
    QPointF,
    QRectF,
    QSignalBlocker,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from rdt_monitor.camera import CameraFrame
from rdt_monitor.domain import SyncConfig
from rdt_monitor.paths import RECIPE_DIRECTORY
from rdt_monitor.recipes import (
    RecipeProfile,
    SpecimenDetails,
    StoredRecipe,
    load_recipe,
    save_managed_recipe,
    specimen_setup,
)
from rdt_monitor.replay import (
    Image,
    MarkerAppearance,
    Preview,
    Region,
    ReplayRecipe,
    fixture_recipe,
)


def _fit_dialog_to_screen(
    dialog: QDialog,
    preferred_size: tuple[int, int],
    minimum_size: tuple[int, int],
) -> None:
    """Size and center a dialog within the owning Windows screen's usable area."""
    parent = dialog.parentWidget()
    screen = parent.screen() if parent is not None else QApplication.primaryScreen()
    if screen is None:
        return
    available = screen.availableGeometry().adjusted(12, 12, -12, -12)
    width = min(preferred_size[0], available.width())
    height = min(preferred_size[1], available.height())
    dialog.setMinimumSize(min(minimum_size[0], width), min(minimum_size[1], height))
    dialog.resize(width, height)
    dialog.move(available.center() - dialog.rect().center())


class LiveView(QWidget):
    """Aspect-preserving preview with source-aligned marker and position regions."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(320, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._image = QImage()
        self._recipe: ReplayRecipe | None = fixture_recipe()
        self.inspection_region: Region | None = None

    def display(self, preview: Preview, recipe: ReplayRecipe) -> None:
        """Copy source pixels before handing ownership to Qt rendering.

        Args:
            preview (Preview): Exact source frame and its synchronization result.
            recipe (ReplayRecipe): Matching frozen region definitions.
        """
        self._display_image(preview.frame.image)
        self._recipe = recipe
        self.update()

    def display_camera(self, frame: CameraFrame, recipe: ReplayRecipe | None = None) -> None:
        """Display camera pixels with only explicitly selected trial outlines.

        Args:
            frame (CameraFrame): Exact live frame and host-read completion time.
            recipe (ReplayRecipe | None): Locked trial regions, or no overlays.
        """
        self._display_image(frame.image)
        self._recipe = recipe
        self.update()

    def _display_image(self, image: Image) -> None:
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        height, width = rgb.shape[:2]
        self._image = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888).copy()

    def clear(self) -> None:
        """Remove the previous run's image so it cannot appear live on restart."""
        self._image = QImage()
        self.update()

    def image_rect(self) -> QRectF:
        """Return the actual displayed image bounds, excluding letterbox margins.

        Returns:
            QRectF: Centered image rectangle, or empty bounds without an image.
        """
        if self._image.isNull():
            return QRectF()
        size = self._image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF(
            (self.width() - size.width()) / 2, (self.height() - size.height()) / 2, size.width(), size.height()
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        """Render letterboxed pixels and outlines without changing widget geometry.

        Args:
            event (QPaintEvent): Qt paint notification.
        """
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#08090C"))
        if self._image.isNull():
            painter.setPen(QColor("#9AA0A6"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No source frame")
            return
        target = self.image_rect()
        painter.drawImage(target, self._image)
        self._paint_regions(painter, target)

    def _paint_regions(self, painter: QPainter, target: QRectF) -> None:
        regions = []
        if self._recipe is not None:
            regions.extend(
                (
                    (self._recipe.marker, "#3B82F6", "START MARKER"),
                    (self._recipe.position, "#EAB308", "POSITION MARKER"),
                )
            )
        if self.inspection_region is not None:
            regions.append((self.inspection_region, "#22D3EE", "INSPECTION ROI"))
        for region, color, label in regions:
            rectangle = QRectF(
                target.left() + region.left * target.width(),
                target.top() + region.top * target.height(),
                region.width * target.width(),
                region.height * target.height(),
            )
            painter.setPen(QPen(QColor(color), 2))
            painter.drawRect(rectangle)
            painter.drawText(QPointF(rectangle.left(), max(target.top() + 14, rectangle.top() - 6)), label)


class RegionEditor(LiveView):
    """Frozen-image region editor with source-aligned drawing, moving, and resizing."""

    regionChanged = Signal(int, object)
    selectionChanged = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.regions: tuple[Region | None, Region | None] = (None, None)
        self.active_role = 0
        self.single_region = False
        self.region_labels = ("START", "POSITION")
        self._mode = ""
        self._handle = ""
        self._origin = QPointF()
        self._original = QRectF()
        self._pending: QRectF | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Frozen camera marker region editor")

    def select_region(self, role: int) -> None:
        """Select Start (zero) or Position (one) for drawing and overlap priority.

        Args:
            role (int): Region role, zero or one.

        Raises:
            ValueError: If the role is unknown.
        """
        if role not in (0, 1):
            raise ValueError("Region role must be Start or Position")
        self.active_role = role
        self.selectionChanged.emit(role)
        self.update()

    def clear_selected(self) -> None:
        """Clear only the selected region, leaving the other region unchanged."""
        self.regionChanged.emit(self.active_role, None)

    def _rectangle(self, role: int) -> QRectF:
        region = self.regions[role]
        return QRectF(region.left, region.top, region.width, region.height) if region is not None else QRectF()

    def _screen_rect(self, region: QRectF) -> QRectF:
        target = self.image_rect()
        return QRectF(
            target.left() + region.left() * target.width(),
            target.top() + region.top() * target.height(),
            region.width() * target.width(),
            region.height() * target.height(),
        )

    def _handles(self, rectangle: QRectF) -> dict[str, QPointF]:
        return {
            "nw": rectangle.topLeft(),
            "n": QPointF(rectangle.center().x(), rectangle.top()),
            "ne": rectangle.topRight(),
            "e": QPointF(rectangle.right(), rectangle.center().y()),
            "se": rectangle.bottomRight(),
            "s": QPointF(rectangle.center().x(), rectangle.bottom()),
            "sw": rectangle.bottomLeft(),
            "w": QPointF(rectangle.left(), rectangle.center().y()),
        }

    def _hit_handle(self, position: QPointF) -> str:
        if self.regions[self.active_role] is None:
            return ""
        for name, center in self._handles(self._screen_rect(self._rectangle(self.active_role))).items():
            if QRectF(center.x() - 7, center.y() - 7, 14, 14).contains(position):
                return name
        return ""

    def _can_commit(self, rectangle: QRectF) -> bool:
        return rectangle.width() >= min(1, 2 / self._image.width()) and rectangle.height() >= min(
            1, 2 / self._image.height()
        )

    def _point(self, position: QPointF) -> QPointF:
        target = self.image_rect()
        return QPointF(
            min(1, max(0, (position.x() - target.left()) / target.width())),
            min(1, max(0, (position.y() - target.top()) / target.height())),
        )

    def _paint_regions(self, painter: QPainter, target: QRectF) -> None:
        painter.save()
        painter.setClipRect(target)
        labels: list[QRectF] = []
        for role in (1 - self.active_role, self.active_role):
            color = "#3B82F6" if role == 0 else "#EAB308"
            label = self.region_labels[role]
            rectangle = (
                self._pending if role == self.active_role and self._pending is not None else self._rectangle(role)
            )
            if rectangle.isEmpty():
                continue
            screen = self._screen_rect(rectangle)
            painter.setPen(QPen(QColor(color), 2))
            painter.drawRect(screen)
            label_width = painter.fontMetrics().horizontalAdvance(label) + 10
            label_rect = QRectF(
                min(screen.left(), target.right() - label_width),
                max(target.top(), screen.top() - 23),
                label_width,
                21,
            )
            for previous in labels:
                if label_rect.intersects(previous):
                    label_rect.moveTop(min(target.bottom() - 21, previous.bottom() + 3))
            labels.append(label_rect)
            painter.fillRect(label_rect, QColor("#0F1115"))
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, label)
            if role == self.active_role:
                for center in self._handles(screen).values():
                    painter.fillRect(QRectF(center.x() - 4, center.y() - 4, 8, 8), QColor(color))
        painter.restore()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Begin an image-confined drawing, move, or resize gesture.

        Args:
            event (QMouseEvent): Native pointer press.
        """
        if event.button() != Qt.MouseButton.LeftButton or not self.image_rect().contains(event.position()):
            return
        self._handle = self._hit_handle(event.position())
        self._mode = "resize" if self._handle else "draw"
        if not self._handle and self.regions[self.active_role] is not None:
            for role in (self.active_role, 1 - self.active_role):
                if self.regions[role] is not None and self._screen_rect(self._rectangle(role)).contains(
                    event.position()
                ):
                    self.select_region(role)
                    self._mode = "move"
                    break
        self._origin = self._point(event.position())
        self._original = self._rectangle(self.active_role)
        self._pending = QRectF(self._origin, self._origin) if self._mode == "draw" else QRectF(self._original)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Update geometry in image coordinates, clamping gestures at image edges.

        Args:
            event (QMouseEvent): Native pointer movement.
        """
        if not self._mode:
            handle = self._hit_handle(event.position())
            cursor = Qt.CursorShape.CrossCursor
            if handle:
                cursor = {
                    "nw": Qt.CursorShape.SizeFDiagCursor,
                    "se": Qt.CursorShape.SizeFDiagCursor,
                    "ne": Qt.CursorShape.SizeBDiagCursor,
                    "sw": Qt.CursorShape.SizeBDiagCursor,
                    "n": Qt.CursorShape.SizeVerCursor,
                    "s": Qt.CursorShape.SizeVerCursor,
                    "e": Qt.CursorShape.SizeHorCursor,
                    "w": Qt.CursorShape.SizeHorCursor,
                }[handle]
            elif any(
                region is not None and self._screen_rect(self._rectangle(role)).contains(event.position())
                for role, region in enumerate(self.regions)
            ):
                cursor = Qt.CursorShape.SizeAllCursor
            self.setCursor(cursor)
            return
        point = self._point(event.position())
        rectangle = QRectF(self._original)
        if self._mode == "draw":
            rectangle = QRectF(self._origin, point).normalized()
        elif self._mode == "move":
            rectangle.moveLeft(min(1 - rectangle.width(), max(0, rectangle.left() + point.x() - self._origin.x())))
            rectangle.moveTop(min(1 - rectangle.height(), max(0, rectangle.top() + point.y() - self._origin.y())))
        else:
            minimum_width = min(rectangle.width(), 2 / self._image.width())
            minimum_height = min(rectangle.height(), 2 / self._image.height())
            if "w" in self._handle:
                rectangle.setLeft(min(point.x(), rectangle.right() - minimum_width))
            if "e" in self._handle:
                rectangle.setRight(max(point.x(), rectangle.left() + minimum_width))
            if "n" in self._handle:
                rectangle.setTop(min(point.y(), rectangle.bottom() - minimum_height))
            if "s" in self._handle:
                rectangle.setBottom(max(point.y(), rectangle.top() + minimum_height))
        self._pending = rectangle
        if self._can_commit(rectangle):
            self.regionChanged.emit(
                self.active_role, Region(rectangle.left(), rectangle.top(), rectangle.width(), rectangle.height())
            )
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Commit the gesture and advance from a newly drawn Start to Position.

        Args:
            event (QMouseEvent): Native pointer release.
        """
        if event.button() != Qt.MouseButton.LeftButton or not self._mode:
            return
        self.mouseMoveEvent(event)
        if self._mode == "draw" and self._pending is not None:
            target = self._screen_rect(self._pending)
            other_role = 1 - self.active_role
            if target.width() < 4 and target.height() < 4 and self.regions[other_role] is not None:
                if self._screen_rect(self._rectangle(other_role)).contains(event.position()):
                    self.select_region(other_role)
        advance = (
            self._mode == "draw"
            and not self.single_region
            and self.active_role == 0
            and self.regions[0] is not None
            and self._pending is not None
            and self._can_commit(self._pending)
        )
        self._mode = ""
        self._pending = None
        if advance:
            self.select_region(1)
        self.update()


class ReplaySettings(QDialog):
    """Development-only marker settings; no supervisor or qualification claim.

    Args:
        recipe (ReplayRecipe): Current unqualified settings.
        parent (QWidget): Owning window.
        camera_image (QImage | None): Frozen camera setup frame; requires explicit regions and confirmation.
        specimen_id (str): Specimen identity associated with saved camera settings.
    """

    def __init__(
        self, recipe: ReplayRecipe, parent: QWidget | None, *, camera_image: QImage | None = None, specimen_id: str = ""
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Cycle synchronization setup" if camera_image is not None else "Replay settings")
        self.recipe = recipe
        self.specimen_id = specimen_id
        self.run_setup: StoredRecipe | None = None
        self._recipe_path: Path | None = None
        self._stored_recipe: tuple[StoredRecipe, Path] | None = None
        self._loaded_references: tuple[MarkerAppearance, MarkerAppearance] | None = None
        self._reference_geometry: tuple[Region, Region] | None = None
        self.recognition_mode: QComboBox | None = None
        layout = QVBoxLayout(self)
        self.preview: RegionEditor | None = None
        self._confirmed: QCheckBox | None = None
        self.role_buttons: list[QPushButton] = []
        settings_layout = layout
        if camera_image is not None:
            self.resize(1000, 680)
            self.setMinimumSize(820, 540)
            workspace = QHBoxLayout()
            layout.addLayout(workspace, 1)
            image_layout = QVBoxLayout()
            workspace.addLayout(image_layout, 1)
            image_layout.addWidget(QLabel("FROZEN CAMERA FRAME / synchronization setup"))
            self.preview = RegionEditor()
            self.preview.setMinimumSize(320, 260)
            self.preview._image = camera_image.copy()
            self.preview._recipe = None
            role_bar = QHBoxLayout()
            self._role_group = QButtonGroup(self)
            for role, name in enumerate(("Start marker", "Position marker")):
                button = QPushButton(name)
                button.setCheckable(True)
                button.setProperty("regionRole", "start" if role == 0 else "position")
                button.setToolTip(f"Select {name.lower()}")
                button.clicked.connect(lambda checked, role=role: self.preview.select_region(role))
                self._role_group.addButton(button, role)
                self.role_buttons.append(button)
                role_bar.addWidget(button)
            self.role_buttons[0].setChecked(True)
            self.clear_region_button = QToolButton()
            self.clear_region_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon))
            self.clear_region_button.setToolTip("Clear selected region")
            self.clear_region_button.setAccessibleName("Clear selected region")
            self.clear_region_button.setEnabled(False)
            self.clear_region_button.clicked.connect(self.preview.clear_selected)
            role_bar.addWidget(self.clear_region_button)
            role_bar.addStretch()
            image_layout.addLayout(role_bar)
            image_layout.addWidget(self.preview, 1)
            side = QWidget()
            side.setFixedWidth(340)
            settings_layout = QVBoxLayout(side)
            settings_layout.setContentsMargins(8, 0, 0, 0)
            workspace.addWidget(side)
            self.recipe_identity = QLabel(f"Specimen: {self.specimen_id or '-'}")
            self.recipe_identity.setTextFormat(Qt.TextFormat.PlainText)
            self.recipe_identity.setWordWrap(True)
            settings_layout.addWidget(self.recipe_identity)
            self.setup_tabs = QTabWidget()
            settings_layout.addWidget(self.setup_tabs)
            basic, advanced = QWidget(), QWidget()
            self.setup_tabs.addTab(basic, "Basic")
            self.setup_tabs.addTab(advanced, "Advanced")
            settings_layout = QVBoxLayout(basic)
            self._advanced_layout = QVBoxLayout(advanced)
            self.advanced_panel = QWidget()
            advanced_scroll = QScrollArea()
            advanced_scroll.setWidgetResizable(True)
            advanced_scroll.setFrameShape(QFrame.Shape.NoFrame)
            advanced_scroll.setWidget(self.advanced_panel)
            self._advanced_layout.addWidget(advanced_scroll)
            self.advanced_layout = QVBoxLayout(self.advanced_panel)
            identity_form = QFormLayout()
            self.specimen_input = QLineEdit(specimen_id)
            self.specimen_input.setMaxLength(128)
            self.specimen_name, self.specimen_batch = QLineEdit(), QLineEdit()
            self.specimen_name.setMaxLength(128)
            self.specimen_batch.setMaxLength(128)
            identity_form.addRow("Specimen serial", self.specimen_input)
            identity_form.addRow("Name (optional)", self.specimen_name)
            identity_form.addRow("Batch (optional)", self.specimen_batch)
            settings_layout.addLayout(identity_form)
            self.specimen_input.textChanged.connect(self._identity_changed)
            self.specimen_name.textChanged.connect(self._settings_changed)
            self.specimen_batch.textChanged.connect(self._settings_changed)
            self.purpose_label = QLabel("Choose a named recipe, then check this specimen's setup.")
            self.purpose_label.setWordWrap(True)
            self.purpose_label.setTextFormat(Qt.TextFormat.PlainText)
            settings_layout.addWidget(self.purpose_label)
            metadata = QFormLayout()
            self.recipe_name = QLineEdit()
            self.recipe_name.setMaxLength(128)
            self.recipe_name.setPlaceholderText("e.g. A-type standard bending")
            self.recipe_notes = QPlainTextEdit()
            self.recipe_notes.setMaximumHeight(80)
            metadata.addRow("Recipe name", self.recipe_name)
            metadata.addRow("Purpose notes", self.recipe_notes)
            self.advanced_layout.addLayout(metadata)
            self.detector_description = QLabel("No detector selected. Use Collect and train to bind a trained model.")
            self.detector_description.setTextFormat(Qt.TextFormat.PlainText)
            self.detector_description.setWordWrap(True)
            self.advanced_layout.addWidget(self.detector_description)
            decisions = QFormLayout()
            self.detector_threshold, self.detector_margin = QDoubleSpinBox(), QDoubleSpinBox()
            self._decision_baseline = (0.5, 0.05)
            self.detector_threshold.setRange(0.001, 0.999)
            self.detector_margin.setRange(0, 0.5)
            for spin, value in ((self.detector_threshold, 0.5), (self.detector_margin, 0.05)):
                spin.setDecimals(3)
                spin.setValue(value)
                spin.setEnabled(False)
            decisions.addRow("Threshold", self.detector_threshold)
            decisions.addRow("Review margin", self.detector_margin)
            self.advanced_layout.addLayout(decisions)
            recipe_controls = QHBoxLayout()
            self.load_recipe_button = QPushButton("Load recipe")
            self.load_recipe_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton))
            self.load_recipe_button.setToolTip("Load specimen and synchronization settings from JSON")
            self.load_recipe_button.clicked.connect(self._load_recipe)
            self.store_recipe_button = QPushButton("Save recipe")
            self.store_recipe_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton))
            self.store_recipe_button.setToolTip("Save specimen and synchronization settings to JSON")
            self.store_recipe_button.clicked.connect(self._store_recipe)
            recipe_controls.addWidget(self.load_recipe_button)
            self.advanced_layout.addWidget(self.store_recipe_button)
            settings_layout.addLayout(recipe_controls)
            self.recipe_file = QLabel("Recipe: unsaved")
            self.recipe_file.setTextFormat(Qt.TextFormat.PlainText)
            self.recipe_file.setWordWrap(True)
            settings_layout.addWidget(self.recipe_file)
            self.refresh_reference_button = QPushButton("Use current marker appearance")
            self.refresh_reference_button.clicked.connect(self._refresh_marker_references)
            settings_layout.addWidget(self.refresh_reference_button)
            instruction = QLabel(
                "Check both markers and the cyan inspection ROI after every remount. "
                "Marker adjustment does not align the inspected surface. Exercise test cycles before monitoring."
            )
            instruction.setWordWrap(True)
            settings_layout.addWidget(instruction)
        self._coordinate_panel = QWidget()
        coordinate_form = QFormLayout(self._coordinate_panel)
        coordinate_form.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        if self.preview is not None:
            self.recognition_mode = QComboBox()
            self.recognition_mode.addItems(["Mark appearance", "Brightness (legacy)"])
            self.recognition_mode.setToolTip(
                "Appearance uses the marks in the frozen image; brightness is diagnostic only"
            )
            form.addRow("Recognition", self.recognition_mode)
        self._regions: list[list[QDoubleSpinBox]] = []
        for title, region in (("Start marker", recipe.marker), ("Position marker", recipe.position)):
            row = QGridLayout()
            inputs = []
            for index, (name, value) in enumerate(
                zip(("X", "Y", "W", "H"), (region.left, region.top, region.width, region.height), strict=True)
            ):
                row_index, column = (index // 2, index % 2 * 2) if camera_image is not None else (0, index * 2)
                row.addWidget(QLabel(name), row_index, column)
                spin = QDoubleSpinBox()
                spin.setRange(0, 100)
                spin.setDecimals(4 if camera_image is not None else 1)
                spin.setSuffix(" %")
                spin.setValue(value * 100 if camera_image is None else 0)
                spin.setAccessibleName(f"{title} {name} percent")
                row.addWidget(spin, row_index, column + 1)
                inputs.append(spin)
            self._regions.append(inputs)
            if camera_image is not None:
                title_label = QLabel(title)
                title_label.setObjectName("startRegionLabel" if len(self._regions) == 1 else "positionRegionLabel")
                coordinate_form.addRow(title_label)
                coordinate_form.addRow(row)
            else:
                coordinate_form.addRow(title, row)
        if self.preview is None:
            settings_layout.addWidget(self._coordinate_panel)
        self._brightness = QSpinBox()
        self._brightness.setRange(0, 255)
        self._brightness.setValue(recipe.brightness)
        form.addRow("Bright pixel cutoff (0-255)", self._brightness)
        self._stable = QSpinBox()
        self._stable.setRange(1, 120)
        self._stable.setValue(recipe.synchronization.stable_frames)
        form.addRow("Stable observations (frames)", self._stable)
        self._gap = QDoubleSpinBox()
        self._gap.setRange(0.001, 60)
        self._gap.setDecimals(3)
        self._gap.setSuffix(" s")
        self._gap.setValue(recipe.synchronization.max_gap_seconds)
        form.addRow("Observation gap limit", self._gap)
        self._timeout = QDoubleSpinBox()
        self._timeout.setRange(0.01, 3600)
        self._timeout.setSuffix(" s")
        self._timeout.setValue(recipe.synchronization.cycle_timeout_seconds)
        form.addRow("Cycle-start timeout", self._timeout)
        technical_layout = self.advanced_layout if self.preview is not None else settings_layout
        technical_layout.addLayout(form)
        if self.preview is not None:
            self.advanced_button = QToolButton()
            self.advanced_button.setText("Advanced coordinates")
            self.advanced_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.advanced_button.setArrowType(Qt.ArrowType.RightArrow)
            self.advanced_button.setCheckable(True)
            self.advanced_button.toggled.connect(self._toggle_coordinates)
            technical_layout.addWidget(self.advanced_button)
            technical_layout.addWidget(self._coordinate_panel)
            self._coordinate_panel.hide()
            settings_layout.addStretch()
            self.preview.regionChanged.connect(self._canvas_changed)
            self.preview.selectionChanged.connect(self._select_role)
            self._confirmed = QCheckBox("Setup and test cycles checked / counting only")
            self._confirmed.toggled.connect(self._validate)
            layout.addWidget(self._confirmed)
        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setObjectName("warning")
        self._error.setMinimumHeight(36)
        layout.addWidget(self._error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        if self.preview is not None:
            self.save_button.setText("Use for this run")
        layout.addWidget(buttons)
        for inputs in self._regions:
            for spin in inputs:
                spin.valueChanged.connect(self._settings_changed)
        for spin in (self._brightness, self._stable, self._gap, self._timeout):
            spin.valueChanged.connect(self._settings_changed)
        if self.recognition_mode is not None:
            self.recognition_mode.currentIndexChanged.connect(self._recognition_changed)
            self._brightness.setEnabled(False)
        if self.preview is not None:
            self._validate()
            _fit_dialog_to_screen(self, (1000, 680), (820, 540))

    def _identity_changed(self) -> None:
        self.specimen_id = self.specimen_input.text().strip()
        self.recipe_identity.setText(f"Specimen: {self.specimen_id or '-'}")
        self._settings_changed()

    def _refresh_marker_references(self) -> None:
        self._loaded_references = None
        self._settings_changed()

    def _toggle_coordinates(self, expanded: bool) -> None:
        self._coordinate_panel.setVisible(expanded)
        self.advanced_button.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)

    def _recognition_changed(self) -> None:
        self._brightness.setEnabled(self.recognition_mode.currentIndex() == 1)
        self._settings_changed()

    def _select_role(self, role: int) -> None:
        self.role_buttons[role].setChecked(True)
        self.clear_region_button.setEnabled(self.preview.regions[role] is not None)

    def _store_recipe(self) -> None:
        if self.preview is None or self._confirmed is None:
            self._error.setText("Reusable recipes require camera setup")
            return
        try:
            original = self._stored_recipe[0] if self._stored_recipe is not None else None
            detector = original.detector if original is not None else None
            if detector is not None:
                detector = replace(
                    detector,
                    threshold=(
                        detector.threshold
                        if self.detector_threshold.value() == self._decision_baseline[0]
                        else self.detector_threshold.value()
                    ),
                    review_margin=(
                        detector.review_margin
                        if self.detector_margin.value() == self._decision_baseline[1]
                        else self.detector_margin.value()
                    ),
                )
            profile = RecipeProfile(
                original.profile.family_id if original is not None and original.profile is not None else uuid4().hex,
                uuid4().hex,
                self.recipe_name.text().strip(),
                self.recipe_notes.toPlainText().strip(),
            )
            stored = StoredRecipe(
                self.specimen_id.strip(),
                self._candidate_recipe(require_confirmation=False),
                self.preview._image.width(),
                self.preview._image.height(),
                detector,
                profile,
                SpecimenDetails(self.specimen_name.text().strip(), self.specimen_batch.text().strip()),
            )
        except (OSError, ValueError) as error:
            self._error.setText(str(error))
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save new recipe revision (original is preserved)",
            str(RECIPE_DIRECTORY / "synchronization-recipe.json"),
            "JSON recipe (*.json)",
        )
        if not path:
            return
        try:
            save_managed_recipe(
                Path(path),
                stored,
                source=self._stored_recipe[1] if self._stored_recipe is not None else None,
            )
        except (OSError, ValueError) as error:
            self._error.setText(f"Recipe not saved: {error}")
            return
        self._recipe_path = Path(path)
        self._stored_recipe = (stored, self._recipe_path)
        self._decision_baseline = (self.detector_threshold.value(), self.detector_margin.value())
        self.recipe = stored.recipe
        self._loaded_references = (
            (stored.recipe.marker_appearance, stored.recipe.position_appearance)
            if stored.recipe.marker_appearance is not None and stored.recipe.position_appearance is not None
            else None
        )
        self._reference_geometry = (stored.recipe.marker, stored.recipe.position)
        self.purpose_label.setText(f"{profile.name}\n{profile.notes}\n{stored.mode_label}")
        self._confirmed.setChecked(False)
        self.recipe_file.setText(f"Recipe saved: {self._recipe_path.name}")
        self.recipe_file.setToolTip(path)
        self._error.clear()

    def _load_recipe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load synchronization recipe", str(RECIPE_DIRECTORY), "JSON recipe (*.json)"
        )
        if not path:
            return
        try:
            stored = load_recipe(Path(path))
        except (OSError, ValueError) as error:
            self._error.setText(f"Recipe not loaded: {error}")
            return
        self._apply_stored_recipe(stored, Path(path))

    def _apply_stored_recipe(self, stored: StoredRecipe, path: Path) -> bool:
        if self.preview is None or self.recognition_mode is None or self._confirmed is None:
            self._error.setText("Recipe loading requires camera setup")
            return False
        try:
            if (stored.image_width, stored.image_height) != (self.preview._image.width(), self.preview._image.height()):
                raise ValueError("Recipe image dimensions differ from this camera frame; configure new regions")
            settings = stored.recipe
            controls = (
                (self._brightness, settings.brightness),
                (self._stable, settings.synchronization.stable_frames),
                (self._gap, settings.synchronization.max_gap_seconds),
                (self._timeout, settings.synchronization.cycle_timeout_seconds),
            )
            if any(not control.minimum() <= value <= control.maximum() for control, value in controls):
                raise ValueError("Recipe timing or brightness is outside supported setup limits")
        except (OSError, ValueError) as error:
            self._error.setText(f"Recipe not loaded: {error}")
            return False
        self.recipe = settings
        self.recipe_identity.setText(f"Specimen: {self.specimen_id}")
        self.specimen_name.setText(stored.specimen.name)
        self.specimen_batch.setText(stored.specimen.batch)
        self.recipe_name.setText(stored.profile.name if stored.profile is not None else path.stem)
        self.recipe_notes.setPlainText(stored.profile.notes if stored.profile is not None else "")
        self.purpose_label.setText(f"{self.recipe_name.text()}\n{self.recipe_notes.toPlainText()}\n{stored.mode_label}")
        self.preview.inspection_region = stored.detector.region if stored.detector is not None else None
        if stored.detector is not None:
            self.detector_description.setText(
                f"Model SHA-256: {stored.detector.model_sha256}\n"
                f"Training ROI: {stored.detector.region}\n"
                "Model/ROI changes require a newly trained and validated family recipe."
            )
            self.detector_threshold.setValue(stored.detector.threshold)
            self.detector_margin.setValue(stored.detector.review_margin)
        else:
            self.detector_description.setText("Counting only. Use Collect and train to bind a trained model.")
        self.detector_threshold.setEnabled(stored.detector is not None)
        self.detector_margin.setEnabled(stored.detector is not None)
        self._decision_baseline = (self.detector_threshold.value(), self.detector_margin.value())
        for inputs, region in zip(self._regions, (settings.marker, settings.position), strict=True):
            for spin, value in zip(inputs, (region.left, region.top, region.width, region.height), strict=True):
                with QSignalBlocker(spin):
                    spin.setValue(value * 100)
        for control, value in controls:
            with QSignalBlocker(control):
                control.setValue(value)
        with QSignalBlocker(self.recognition_mode):
            self.recognition_mode.setCurrentIndex(0 if settings.marker_appearance is not None else 1)
        self._brightness.setEnabled(settings.marker_appearance is None)
        self._loaded_references = (
            (settings.marker_appearance, settings.position_appearance)
            if settings.marker_appearance is not None and settings.position_appearance is not None
            else None
        )
        geometry = [Region(*(spin.value() / 100 for spin in inputs)) for inputs in self._regions]
        self._reference_geometry = (geometry[0], geometry[1])
        self._confirmed.setChecked(False)
        self._preview_regions()
        self._validate()
        self._recipe_path = Path(path)
        self._stored_recipe = (stored, path)
        self.recipe_file.setText(f"Recipe loaded: {self._recipe_path.name} | {stored.mode_label}")
        self.recipe_file.setToolTip(stored.description(path))
        bound = stored.detector is not None
        self.store_recipe_button.setEnabled(True)
        if self._confirmed is not None:
            self._confirmed.setText(
                "Markers, inspection crop and test cycles checked / UNQUALIFIED"
                if bound
                else "Setup and test cycles checked / counting only"
            )
        self.save_button.setText("Use for this run")
        return True

    def _canvas_changed(self, role: int, region: Region | None) -> None:
        values = (region.left, region.top, region.width, region.height) if region is not None else (0, 0, 0, 0)
        previous = tuple(spin.value() for spin in self._regions[role])
        for spin, value in zip(self._regions[role], values, strict=True):
            with QSignalBlocker(spin):
                spin.setValue(value * 100)
        if tuple(spin.value() for spin in self._regions[role]) != previous:
            self._settings_changed()

    def _settings_changed(self) -> None:
        if self._confirmed is not None:
            self._confirmed.setChecked(False)
        self._preview_regions()
        self._validate()
        if self.preview is not None:
            self.recipe_file.setText("Recipe: unsaved changes")

    def _preview_regions(self) -> None:
        if self.preview is None:
            return
        regions: list[Region | None] = []
        for inputs in self._regions:
            try:
                regions.append(Region(*(spin.value() / 100 for spin in inputs)))
            except ValueError:
                regions.append(None)
        self.preview.regions = (regions[0], regions[1])
        self.preview._recipe = (
            replace(self.recipe, marker=regions[0], position=regions[1])
            if regions[0] is not None and regions[1] is not None
            else None
        )
        self._select_role(self.preview.active_role)
        self.preview.update()

    def _candidate_recipe(self, *, require_confirmation: bool) -> ReplayRecipe:
        regions = []
        for role, inputs in enumerate(self._regions):
            values = [spin.value() / 100 for spin in inputs]
            if self.preview is not None and (values[2] <= 0 or values[3] <= 0):
                raise ValueError(f"{'Start' if role == 0 else 'Position'} region is not set")
            region = Region(*values)
            if self.preview is not None:
                width, height = self.preview._image.width(), self.preview._image.height()
                if int((region.left + region.width) * width) <= int(region.left * width) or int(
                    (region.top + region.height) * height
                ) <= int(region.top * height):
                    raise ValueError("Each region must cover at least one source image pixel")
            regions.append(region)
        if self._confirmed is not None and regions[0] == regions[1]:
            raise ValueError("Select distinct start and position regions; shared-marker qualification is unavailable")
        synchronization = SyncConfig(self._stable.value(), self._gap.value(), self._timeout.value())
        if require_confirmation and self._confirmed is not None and not self._confirmed.isChecked():
            raise ValueError("Confirm regions and timing before starting synchronization")
        candidate = replace(
            self.recipe,
            marker=regions[0],
            position=regions[1],
            brightness=self._brightness.value(),
            synchronization=synchronization,
            marker_appearance=None,
            position_appearance=None,
            position_ink_min=None,
        )
        if self.recognition_mode is not None and self.recognition_mode.currentIndex() == 0:
            if self.preview is None:
                raise ValueError("Marker appearance requires a camera setup frame")
            if self._loaded_references is not None and tuple(regions) == self._reference_geometry:
                marker_reference, position_reference = self._loaded_references
            else:
                converted = self.preview._image.convertToFormat(QImage.Format.Format_BGR888)
                pixels = np.frombuffer(converted.constBits(), dtype=np.uint8)
                pixels = pixels.reshape(converted.height(), converted.bytesPerLine())[:, : converted.width() * 3]
                source = pixels.reshape(converted.height(), converted.width(), 3)
                marker_reference = MarkerAppearance.capture(source, regions[0])
                position_reference = MarkerAppearance.capture(source, regions[1])
            candidate = replace(
                candidate,
                marker_appearance=marker_reference,
                position_appearance=position_reference,
                position_ink_min=self.recipe.position_ink_min,
            )
        return candidate

    def _validate(self) -> None:
        try:
            self._candidate_recipe(require_confirmation=False)
        except (OSError, ValueError) as error:
            self._error.setText(str(error))
            self.save_button.setEnabled(False)
            if self._confirmed is not None:
                self._confirmed.setEnabled(False)
                self.store_recipe_button.setEnabled(False)
        else:
            self._error.clear()
            if self._confirmed is not None:
                self._confirmed.setEnabled(True)
                self.store_recipe_button.setEnabled(bool(self.specimen_id.strip()))
            self.save_button.setEnabled(
                self._confirmed is None or (self._confirmed.isChecked() and bool(self.specimen_id.strip()))
            )

    def _save(self) -> None:
        try:
            candidate = self._candidate_recipe(require_confirmation=True)
            if self.preview is not None:
                details = SpecimenDetails(self.specimen_name.text().strip(), self.specimen_batch.text().strip())
                if self._stored_recipe is not None:
                    original = self._stored_recipe[0]
                    if original.detector is not None and (
                        (self.detector_threshold.value(), self.detector_margin.value()) != self._decision_baseline
                    ):
                        raise ValueError("Save a new recipe revision before using changed decision settings")
                    original_name = (
                        original.profile.name if original.profile is not None else self._stored_recipe[1].stem
                    )
                    original_notes = original.profile.notes if original.profile is not None else ""
                    if (
                        self.recipe_name.text().strip() != original_name
                        or self.recipe_notes.toPlainText().strip() != original_notes
                    ):
                        raise ValueError("Save a new recipe revision or discard the changed name/purpose notes")
                    self.run_setup = specimen_setup(original, self.specimen_id, candidate, details)
                else:
                    self.run_setup = StoredRecipe(
                        self.specimen_id,
                        candidate,
                        self.preview._image.width(),
                        self.preview._image.height(),
                        specimen=details,
                    )
        except (OSError, ValueError) as error:
            self._error.setText(str(error))
            return
        self.recipe = candidate
        self.accept()


def _apply_display_mode(mode: str) -> None:
    application = QApplication.instance()
    if application is not None:
        application.setProperty("display_mode", mode)
        stylesheet = files("rdt_monitor").joinpath("styles.qss").read_text(encoding="utf-8")
        if mode == "light":
            stylesheet += files("rdt_monitor").joinpath("styles-light.qss").read_text(encoding="utf-8")
        application.setStyleSheet(stylesheet)
