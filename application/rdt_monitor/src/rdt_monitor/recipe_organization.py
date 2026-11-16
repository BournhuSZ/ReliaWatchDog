"""Create self-contained, human-named recipe folders without changing legacy files."""

import json
import os
import re
import shutil
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from rdt_monitor.recipes import (
    RecipeProfile,
    StoredRecipe,
    file_digest,
    load_recipe,
    save_inspection_recipe,
    save_recipe,
)
from rdt_monitor.replay import Region


def _folder_name(name: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:80].rstrip(" .")
    if not value or value in {".", ".."}:
        value = "Recipe"
    if value.casefold().startswith("detector-"):
        value = f"Recipe {value}"
    if value.split(".")[0].upper() in {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        value = f"Recipe {value}"
    return value


def create_named_recipe(
    root: Path,
    stored: StoredRecipe,
    *,
    model: Path | None = None,
    source: Path | None = None,
    region: Region | None = None,
    threshold: float | None = None,
    review_margin: float | None = None,
) -> Path:
    """Create a named folder and matching JSON, copying the model with verified hashes.

    Args:
        root (Path): Existing library directory.
        stored (StoredRecipe): Recipe and operator-facing name.
        model (Path | None): Model export for a new inspection recipe.
        source (Path | None): Existing legacy recipe being organized.
        region (Region | None): Training ROI for a new model.
        threshold (float | None): Decision threshold for a new model.
        review_margin (float | None): Decision review margin for a new model.

    Returns:
        Path: New recipe JSON inside its named folder.

    Raises:
        OSError: If a file cannot be read, copied or saved.
        ValueError: If the existing recipe or model changed during copying.
    """
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose an existing recipe library folder")
    if source is not None:
        source = source.resolve(strict=True)
        if source.parent != root or load_recipe(source) != stored:
            raise ValueError("Original recipe changed; refresh and try again")
        source_hash = file_digest(source)
    else:
        source_hash = ""
    base = _folder_name(stored.profile.name if stored.profile else source.stem if source else "Recipe")
    used = {p.name.casefold() for p in root.iterdir()}
    name = base
    suffix = 2
    while name.casefold() in used:
        name = f"{base[:72]} ({suffix})"
        suffix += 1
    profile = replace(stored.profile, name=name) if stored.profile else RecipeProfile(uuid4().hex, uuid4().hex, name)
    candidate = replace(stored, profile=profile)
    if source is not None and candidate.detector is not None:
        original_model = candidate.detector.settings(source).model_path
        if (
            file_digest(original_model) != candidate.detector.model_sha256
            or file_digest(original_model.with_suffix(".bin")) != candidate.detector.weights_sha256
        ):
            raise ValueError("The original model differs from its recipe; reload or repair it before organizing")
        model = original_model
    stage = root / f".organizing-{uuid4().hex}"
    destination = root / name
    stage.mkdir()
    try:
        target = stage / f"{name}.json"
        if candidate.detector is None and model is None:
            save_recipe(target, candidate)
        else:
            if model is None:
                raise ValueError("An inspection recipe requires a model")
            detector = candidate.detector
            if region is None and detector is not None:
                region, threshold, review_margin = detector.region, detector.threshold, detector.review_margin
            if region is None or threshold is None or review_margin is None:
                raise ValueError("Inspection region and decision settings are required")
            save_inspection_recipe(target, candidate, model, region, threshold, review_margin)
        if source is not None:
            if file_digest(source) != source_hash:
                raise ValueError("Original recipe changed during organization; try again")
            (stage / ".recipe-origin").write_text(
                json.dumps({"source": source.name, "sha256": source_hash}), encoding="utf-8"
            )
        result = load_recipe(target)
        if result.detector is not None:
            settings = result.detector.settings(target)
            if (
                file_digest(settings.model_path) != result.detector.model_sha256
                or file_digest(settings.model_path.with_suffix(".bin")) != result.detector.weights_sha256
            ):
                raise ValueError("Copied model verification failed")
        if destination.exists():
            raise FileExistsError("Recipe folder was created by another operation; try again")
        os.rename(stage, destination)
    except (OSError, ValueError, TypeError):
        if stage.parent == root and stage.name.startswith(".organizing-") and not stage.is_symlink() and stage.is_dir():
            shutil.rmtree(stage)
        raise
    return destination / f"{name}.json"
