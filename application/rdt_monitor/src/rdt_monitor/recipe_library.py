# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
"""Local recipe catalog with recoverable recipe removal."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Property, QObject, Signal, Slot

from rdt_monitor.model_metadata import training_time
from rdt_monitor.paths import RECIPE_DIRECTORY
from rdt_monitor.recipe_organization import create_named_recipe
from rdt_monitor.recipes import file_digest, load_recipe
from rdt_monitor.replay import Region


def _region_text(region: Region) -> str:
    return f"X {region.left:.1%} · Y {region.top:.1%} · W {region.width:.1%} · H {region.height:.1%}"


def _time_text(value: float | None) -> str:
    return datetime.fromtimestamp(value).astimezone().strftime("%Y-%m-%d %H:%M:%S %z") if value else "Not recorded"


def _discover(root: Path) -> tuple[list[Path], dict[Path, Path]]:
    """Find direct recipes and named folders, hiding unchanged legacy copies."""
    root = root.resolve(strict=True)
    legacy = list(root.glob("*.json"))
    managed = []
    companions = {}
    for folder in root.iterdir():
        if not folder.is_dir() or folder.is_symlink() or folder.name.startswith((".", "detector-")):
            continue
        path = folder / f"{folder.name}.json"
        if path.is_symlink() or not path.is_file():
            continue
        try:
            load_recipe(path)
        except (OSError, ValueError):
            continue
        managed.append(path)
        try:
            info = json.loads((folder / ".recipe-origin").read_text(encoding="utf-8"))
            name = info["source"]
            source = root / name
            if (
                isinstance(name, str)
                and Path(name).name == name
                and not source.is_symlink()
                and source.is_file()
                and file_digest(source) == info["sha256"]
            ):
                companions[path] = source
        except (OSError, ValueError, TypeError, KeyError):
            pass
    hidden = set(companions.values())
    return sorted([p for p in legacy if p not in hidden] + managed, key=lambda p: str(p).casefold()), companions


def _safe_recipe_path(root: Path, relative: str) -> Path:
    path = Path(relative)
    if (
        path.is_absolute()
        or len(path.parts) not in (1, 2)
        or any(p in {".", ".."} or p.startswith(".") for p in path.parts)
    ):
        raise ValueError("Recipe path escapes the library")
    target = root / path
    if target.is_symlink() or target.parent.is_symlink() or not target.parent.resolve().is_relative_to(root):
        raise ValueError("Recipe path cannot use a link or escape the library")
    return target


class RecipeLibrary(QObject):
    """Browse saved recipes without activating a detector or changing a run."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.directory = RECIPE_DIRECTORY
        self._entries = []
        self._family = ""
        self._uut = ""
        self._selected = ""
        self._message = ""
        self._pending = None
        self._truncated = False

    @Property("QVariantMap", notify=changed)
    def status(self) -> dict[str, object]:
        """Return grouped, selection-aware metadata for the catalog."""
        families = self._choices(self._entries, "family")
        rows = [row for row in self._entries if row["family"] == self._family]
        uuts = self._choices(rows, "uut")
        revisions = [row for row in rows if row["uut"] == self._uut]
        selected = next((row for row in revisions if row["path"] == self._selected), None)
        return dict(
            directory=str(self.directory),
            families=families,
            family=self._family,
            uuts=uuts,
            uut=self._uut,
            revisions=revisions,
            selected=self._selected,
            detail=selected or {},
            message=self._message,
            familyCount=len(rows),
            pending=self._pending or {},
            canRestore=bool(self._trash_batches()),
            truncated=self._truncated,
        )

    @staticmethod
    def _choices(rows: list[dict], key: str) -> list[str]:
        return sorted({row[key] for row in rows}, key=lambda name: (name.casefold(), name))

    @Slot()
    def refresh(self) -> None:
        """Scan only direct JSON children; skip invalid files and report their count."""
        entries = []
        invalid = 0
        try:
            root = self.directory.resolve(strict=True)
            files, companions = _discover(root)
            self._truncated = len(files) > 2000
            if len(files) > 2000:
                files = files[:2000]
                self._message = "Showing the first 2,000 JSON files."
            else:
                self._message = ""
            for path in files:
                try:
                    if path.is_symlink():
                        raise ValueError("Linked recipes are not supported")
                    recipe = load_recipe(path)
                    stat = path.stat()
                    digest = file_digest(path)
                except (ValueError, OSError):
                    invalid += 1
                    continue
                specimen = recipe.specimen
                family = specimen.family or "Unassigned family"
                uut = specimen.name or "Unnamed UUT"
                if specimen.article_number:
                    uut += " · " + specimen.article_number
                detector = recipe.detector
                trained = training_time(path.parent / detector.model_file) if detector else ""
                entries.append(
                    dict(
                        path=str(path.resolve()),
                        filename=path.name,
                        relativePath=str(path.relative_to(root)),
                        folder=str(path.parent),
                        companion=str(companions[path].relative_to(root)) if path in companions else "",
                        companionDigest=file_digest(companions[path]) if path in companions else "",
                        fileDigest=digest,
                        created=_time_text(getattr(stat, "st_birthtime", stat.st_ctime if os.name == "nt" else None)),
                        modified=_time_text(stat.st_mtime),
                        trained=_time_text(datetime.fromisoformat(trained).timestamp()) if trained else "Not recorded",
                        family=family,
                        uut=uut,
                        name=specimen.name or "Not recorded",
                        article=specimen.article_number or "Not recorded",
                        batch=specimen.batch or "Not recorded",
                        recipe=recipe.profile.name if recipe.profile else path.stem,
                        mode=recipe.mode_label,
                        model=detector.model_file if detector else "No detector · counting only",
                        digest=detector.model_sha256 if detector else "—",
                        threshold=f"{detector.threshold:.3f} ± {detector.review_margin:.3f}" if detector else "—",
                        dimensions=f"{recipe.image_width} × {recipe.image_height}",
                        startMarker=_region_text(recipe.recipe.marker),
                        positionMarker=_region_text(recipe.recipe.position),
                        markerRecognition="Appearance reference" if recipe.recipe.marker_appearance else "Brightness",
                        inspectionRoi=_region_text(detector.region) if detector else "No model bound",
                        complete=detector is not None,
                    )
                )
        except (OSError, ValueError) as error:
            self._message = f"Cannot read recipe folder: {error}"
        if invalid:
            self._message += ("  " if self._message else "") + f"{invalid} invalid or unreadable JSON file(s) skipped."
        self._entries = entries
        self._select_family(next(iter(self._choices(entries, "family")), ""))
        self.changed.emit()

    def _trash_batches(self) -> list[Path]:
        trash = self.directory / ".recipe-trash"
        if trash.is_symlink() or not trash.is_dir():
            return []
        try:
            return sorted(
                (
                    p
                    for p in trash.iterdir()
                    if p.is_dir()
                    and not p.is_symlink()
                    and (p / "manifest.json").is_file()
                    and (p / "recipes").is_dir()
                    and not (p / "recipes").is_symlink()
                    and any((p / "recipes").glob("*.json"))
                ),
                reverse=True,
            )
        except OSError:
            return []

    def _check_manage(self) -> None:
        owner = self.parent()
        if owner is not None and hasattr(owner, "controller"):
            if not owner.controller.snapshot().can_load_recipe or owner._setup_open or owner._training.capture_active:
                raise ValueError("Stop and finalize monitoring or collection before managing recipes.")

    @Slot()
    def organizeLegacy(self) -> None:
        """Create verified named copies of direct legacy recipes without changing originals."""
        count = 0
        failures = []
        try:
            self._check_manage()
            if self._truncated:
                raise ValueError("Choose a folder with at most 2,000 recipe files.")
            root = self.directory.resolve(strict=True)
            for row in list(self._entries):
                source = Path(row["path"])
                if source.parent != root or source.stem == root.name:
                    continue
                try:
                    if file_digest(source) != row["fileDigest"]:
                        raise ValueError("Recipe changed; refresh and retry")
                    create_named_recipe(root, load_recipe(source), source=source)
                    count += 1
                except (OSError, ValueError, TypeError) as error:
                    failures.append(f"{source.name}: {error}")
            self.refresh()
            self._message = f"Organized {count} recipe(s) into named folders; original files were kept."
            if failures:
                self._message += " Could not organize: " + "; ".join(failures)
        except (OSError, ValueError) as error:
            self._message = f"Recipes could not be organized: {error}"
        self.changed.emit()

    @Slot(str)
    def prepareRemoval(self, kind: str) -> None:
        """Prepare an exact recipe or family removal for explicit confirmation."""
        self._pending = None
        try:
            self._check_manage()
            if self._truncated:
                raise ValueError("Folder has over 2,000 JSON files; choose a smaller folder to manage recipes.")
            if kind == "recipe":
                rows = [row for row in self._entries if row["path"] == self._selected]
                title = "Delete recipe"
            elif kind == "family":
                rows = [row for row in self._entries if row["family"] == self._family]
                title = "Delete family"
            else:
                raise ValueError("Choose a recipe or family first.")
            if not rows:
                raise ValueError("Choose a recipe or family first.")
            owner = self.parent()
            loaded = getattr(getattr(owner, "controller", None), "loaded_recipe", None)
            file_rows = [dict(name=row["relativePath"], sha256=row["fileDigest"]) for row in rows]
            file_rows += [
                dict(name=row["companion"], sha256=row["companionDigest"]) for row in rows if row["companion"]
            ]
            file_rows = list({item["name"]: item for item in file_rows}.values())
            self._pending = dict(
                kind=kind,
                title=title,
                family=self._family,
                label=rows[0]["recipe"] if kind == "recipe" else self._family,
                filenames=[item["name"] for item in file_rows],
                unload=loaded is not None
                and any(
                    _safe_recipe_path(self.directory.resolve(), item["name"]) == loaded[1].resolve()
                    for item in file_rows
                ),
                files=file_rows,
            )
            self._message = ""
        except (OSError, ValueError) as error:
            self._message = str(error)
        self.changed.emit()

    @Slot()
    def cancelRemoval(self) -> None:
        """Discard the prepared operation without changing files."""
        self._pending = None
        self.changed.emit()

    @Slot(result=bool)
    def confirmRemoval(self) -> bool:
        """Move the reviewed recipes to a recoverable folder in the same library."""
        pending = self._pending
        if not pending:
            return False
        moved: list[tuple[Path, Path]] = []
        try:
            self._check_manage()
            root = self.directory.resolve(strict=True)
            expected = {item["name"]: item["sha256"] for item in pending["files"]}
            if pending["kind"] == "family":
                files, companions = _discover(root)
                if len(files) > 2000:
                    raise ValueError("Folder changed; refresh and review the family again.")
                actual = set()
                for path in files:
                    try:
                        if not path.is_symlink():
                            recipe = load_recipe(path)
                            if (recipe.specimen.family or "Unassigned family") == pending["family"]:
                                actual.add(str(path.relative_to(root)))
                                if path in companions:
                                    actual.add(str(companions[path].relative_to(root)))
                    except (OSError, ValueError):
                        continue
                if actual != set(expected):
                    raise ValueError("Family contents changed; refresh and review again.")
            for name, digest in expected.items():
                path = _safe_recipe_path(root, name)
                if not path.is_file() or file_digest(path) != digest:
                    raise ValueError("A selected recipe changed; refresh and review again.")
            trash = root / ".recipe-trash"
            if trash.is_symlink():
                raise ValueError("Recipe recovery folder cannot be a symbolic link.")
            trash.mkdir(exist_ok=True)
            batch = trash / f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}-{uuid4().hex}"
            batch.mkdir()
            (batch / "recipes").mkdir()
            manifest_files = [
                dict(name=item["name"], sha256=item["sha256"], stored=f"{i:06d}.json")
                for i, item in enumerate(pending["files"])
            ]
            (batch / "manifest.json").write_text(json.dumps(dict(version=2, files=manifest_files)), encoding="utf-8")
            for item in manifest_files:
                source, target = _safe_recipe_path(root, item["name"]), batch / "recipes" / item["stored"]
                os.rename(source, target)
                moved.append((source, target))
        except (OSError, ValueError) as error:
            rollback_errors = []
            for source, target in reversed(moved):
                try:
                    os.rename(target, source)
                except OSError as rollback_error:
                    rollback_errors.append(str(rollback_error))
            self._pending = None
            self._message = f"Recipes could not be removed: {error}"
            if rollback_errors:
                self._message += "; some files remain in .recipe-trash: " + "; ".join(rollback_errors)
            self.changed.emit()
            return False
        owner = self.parent()
        if owner is not None and hasattr(owner, "controller"):
            selection = owner.controller.loaded_recipe
            if selection is not None and selection[1].resolve() in {source.resolve() for source, _ in moved}:
                owner.controller.loaded_recipe = None
                owner.controller.camera_recipe = None
                owner._refresh()
        count = len(moved)
        self._pending = None
        self.refresh()
        self._message = f"Moved {count} recipe(s) to recovery. Model files were kept."
        self.changed.emit()
        return True

    @Slot(result=bool)
    def restoreLast(self) -> bool:
        """Restore the most recently removed batch without overwriting existing files."""
        moved: list[tuple[Path, Path]] = []
        try:
            self._check_manage()
            root = self.directory.resolve(strict=True)
            batches = self._trash_batches()
            if not batches:
                raise ValueError("There are no removed recipes to restore.")
            batch = batches[0]
            if batch.is_symlink() or batch.resolve().parent != (root / ".recipe-trash").resolve():
                raise ValueError("Recipe recovery folder is invalid.")
            manifest = json.loads((batch / "manifest.json").read_text(encoding="utf-8"))
            files = manifest["files"]
            version = manifest.get("version")
            if version not in (1, 2) or not isinstance(files, list) or not files or len(files) > 4000:
                raise ValueError("Recipe recovery manifest is invalid.")
            names = set()
            for item in files:
                name = item["name"]
                if not isinstance(name, str) or not name.lower().endswith(".json"):
                    raise ValueError("Recipe recovery filename is invalid.")
                if name in names:
                    raise ValueError("Recipe recovery contains duplicate filenames.")
                names.add(name)
                stored_name = item.get("stored", name) if version == 2 else name
                if not isinstance(stored_name, str) or Path(stored_name).name != stored_name:
                    raise ValueError("Recipe recovery storage filename is invalid.")
                source, target = batch / "recipes" / stored_name, _safe_recipe_path(root, name)
                if target.exists() or target.is_symlink():
                    raise ValueError(f"Cannot restore: {name} already exists in the recipe folder.")
                if source.is_symlink() or not source.is_file() or file_digest(source) != item["sha256"]:
                    raise ValueError(f"Cannot restore: {name} is missing or changed in recovery.")
            for item in files:
                name = item["name"]
                source, target = (
                    batch / "recipes" / (item.get("stored", name) if version == 2 else name),
                    _safe_recipe_path(root, name),
                )
                os.rename(source, target)
                moved.append((source, target))
        except (OSError, ValueError, KeyError, TypeError) as error:
            rollback_errors = []
            for source, target in reversed(moved):
                try:
                    os.rename(target, source)
                except OSError as rollback_error:
                    rollback_errors.append(str(rollback_error))
            self._message = f"Recipes could not be restored: {error}"
            if rollback_errors:
                self._message += "; some files may need manual recovery: " + "; ".join(rollback_errors)
            self.changed.emit()
            return False
        count = len(moved)
        self._pending = None
        self.refresh()
        self._message = f"Restored {count} recipe(s). Select one to load it."
        self.changed.emit()
        return True

    @Slot(str)
    def setDirectory(self, directory: str) -> None:
        """Select a folder and refresh its catalog."""
        self.directory = Path(directory)
        self.refresh()

    @Slot(str)
    def selectFamily(self, family: str) -> None:
        """Select a family and preview its first UUT's first revision."""
        if not any(row["family"] == family for row in self._entries):
            return
        self._select_family(family)
        self.changed.emit()

    def _select_family(self, family: str) -> None:
        self._family = family
        rows = [row for row in self._entries if row["family"] == family]
        self._select_uut(next(iter(self._choices(rows, "uut")), ""))

    @Slot(str)
    def selectUut(self, uut: str) -> None:
        """Select a UUT and preview its first revision."""
        if not any(row["family"] == self._family and row["uut"] == uut for row in self._entries):
            return
        self._select_uut(uut)
        self.changed.emit()

    def _select_uut(self, uut: str) -> None:
        self._uut = uut
        self._selected = next(
            (row["path"] for row in self._entries if row["family"] == self._family and row["uut"] == uut),
            "",
        )

    @Slot(str)
    def selectRecipe(self, path: str) -> None:
        """Select only a visible revision in the current family."""
        if any(
            row["path"] == path and row["family"] == self._family and row["uut"] == self._uut
            for row in self._entries
        ):
            self._selected = path
            self.changed.emit()
