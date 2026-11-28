"""Recipe library grouping and explicit selection behavior."""

import json
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from rdt_monitor.recipe_library import RecipeLibrary
from rdt_monitor.recipes import (
    RecipeProfile,
    SpecimenDetails,
    StoredRecipe,
    file_digest,
    load_recipe,
    save_inspection_recipe,
    save_recipe,
)
from rdt_monitor.replay import fixture_recipe


def test_library_groups_revisions_and_reports_invalid_files(tmp_path):
    base = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile(uuid4().hex, uuid4().hex, "Demo"),
        specimen=SpecimenDetails("Part A", "Lot", "Family A", "001234567890"),
    )
    save_recipe(tmp_path / "one.json", base)
    save_recipe(tmp_path / "two.json", replace(base, profile=replace(base.profile, revision=uuid4().hex)))
    save_recipe(tmp_path / "three.json", replace(base, specimen=SpecimenDetails("Part B", "", "Family A", "")))
    save_recipe(tmp_path / "legacy.json", replace(base, specimen=SpecimenDetails()))
    (tmp_path / "bad.json").write_text("{bad", encoding="utf-8")
    library = RecipeLibrary()
    library.setDirectory(str(tmp_path))
    assert library.status["families"] == ["Family A", "Unassigned family"]
    assert "1 invalid" in library.status["message"]
    assert library.status["family"] == "Family A"
    assert library.status["uuts"] == ["Part A · 001234567890", "Part B"]
    assert [row["uut"] for row in library.status["revisions"]] == ["Part A · 001234567890"] * 2
    path = str((tmp_path / "one.json").resolve())
    assert library.status["selected"] == path
    other_path = str((tmp_path / "three.json").resolve())
    library.selectUut("Part B")
    assert library.status["selected"] == other_path
    assert library.status["detail"]["uut"] == "Part B"
    library.selectUut("Part A · 001234567890")
    assert len(library.status["revisions"]) == 2
    library.selectRecipe(other_path)
    assert library.status["selected"] == path
    assert library.status["detail"]["article"] == "001234567890"
    assert library.status["detail"]["modified"] != "Not recorded"
    assert library.status["detail"]["trained"] == "Not recorded"
    library.selectFamily("Unassigned family")
    legacy = str((tmp_path / "legacy.json").resolve())
    assert library.status["selected"] == legacy
    library.selectRecipe(path)
    assert library.status["selected"] == legacy


def test_training_time_survives_recipe_packaging_and_rejects_changed_weights(tmp_path):
    from rdt_monitor.model_metadata import training_time

    model = tmp_path / "model.xml"
    model.write_bytes(b"model")
    model.with_suffix(".bin").write_bytes(b"weights")
    timestamp = "2026-10-31T12:00:00+00:00"
    (tmp_path / "training-info.json").write_text(
        json.dumps(
            {
                "trained_at": timestamp,
                "model_sha256": file_digest(model),
                "weights_sha256": file_digest(model.with_suffix(".bin")),
            }
        )
    )
    recipe = tmp_path / "recipe.json"
    save_inspection_recipe(
        recipe, StoredRecipe("test", fixture_recipe(), 640, 480), model, fixture_recipe().marker, 0.5
    )
    bundled = tmp_path / load_recipe(recipe).detector.model_file
    assert training_time(bundled) == timestamp
    bundled.with_suffix(".bin").write_bytes(b"changed")
    assert training_time(bundled) == ""


def test_remove_and_restore_family_preserves_model_and_other_families(tmp_path):
    base = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile(uuid4().hex, uuid4().hex, "Demo"),
        specimen=SpecimenDetails("A", "", "Family A", "001234567890"),
    )
    model = tmp_path / "source.xml"
    model.write_bytes(b"model")
    model.with_suffix(".bin").write_bytes(b"weights")
    one, two, other = (tmp_path / name for name in ("one.json", "two.json", "other.json"))
    save_inspection_recipe(one, base, model, fixture_recipe().marker, 0.5)
    saved = load_recipe(one)
    save_recipe(two, replace(saved, profile=replace(saved.profile, revision=uuid4().hex)))
    save_recipe(other, replace(base, specimen=SpecimenDetails("B", "", "Family B", "")))
    bundle = tmp_path / saved.detector.model_file
    before = {p.name: p.read_bytes() for p in (one, two, other)}
    library = RecipeLibrary()
    library.setDirectory(str(tmp_path))
    library.selectFamily("Family A")
    library.prepareRemoval("family")
    assert set(library.status["pending"]["filenames"]) == {"one.json", "two.json"}
    assert library.confirmRemoval()
    assert not one.exists() and not two.exists() and other.read_bytes() == before["other.json"]
    assert bundle.exists() and bundle.with_suffix(".bin").exists()
    assert library.status["canRestore"]
    assert library.restoreLast()
    assert all(p.read_bytes() == before[p.name] for p in (one, two, other))
    assert not library.status["canRestore"]


def test_removal_refuses_changed_recipes_and_restore_refuses_name_conflicts(tmp_path):
    base = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile(uuid4().hex, uuid4().hex, "Demo"),
        specimen=SpecimenDetails("A", "", "Family A", ""),
    )
    path = tmp_path / "one.json"
    save_recipe(path, base)
    library = RecipeLibrary()
    library.setDirectory(str(tmp_path))
    library.selectFamily("Family A")
    library.selectUut("A")
    library.selectRecipe(str(path.resolve()))
    library.prepareRemoval("recipe")
    updated = replace(base, specimen=replace(base.specimen, batch="changed"))
    save_recipe(path, updated)
    assert not library.confirmRemoval() and load_recipe(path) == updated
    library.refresh()
    library.selectFamily("Family A")
    library.selectUut("A")
    library.selectRecipe(str(path.resolve()))
    library.prepareRemoval("recipe")
    assert library.confirmRemoval()
    save_recipe(path, base)
    assert not library.restoreLast()
    assert load_recipe(path) == base and library.status["canRestore"]
    assert "already exists" in library.status["message"]


def test_family_confirmation_rejects_new_member(tmp_path):
    base = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile(uuid4().hex, uuid4().hex, "Demo"),
        specimen=SpecimenDetails("A", "", "Family A", ""),
    )
    first = tmp_path / "first.json"
    save_recipe(first, base)
    library = RecipeLibrary()
    library.setDirectory(str(tmp_path))
    library.selectFamily("Family A")
    library.prepareRemoval("family")
    second = tmp_path / "second.json"
    save_recipe(second, base)
    assert not library.confirmRemoval()
    assert first.exists() and second.exists()
    assert "contents changed" in library.status["message"]


def test_family_removal_rolls_back_if_a_move_fails(tmp_path, monkeypatch):
    import rdt_monitor.recipe_library as catalog

    base = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile(uuid4().hex, uuid4().hex, "Demo"),
        specimen=SpecimenDetails("A", "", "Family A", ""),
    )
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    save_recipe(first, base)
    save_recipe(second, base)
    original_rename = catalog.os.rename

    def fail_second(source, destination):
        if source == second:
            raise OSError("Injected second move failure")
        return original_rename(source, destination)

    monkeypatch.setattr(catalog.os, "rename", fail_second)
    library = RecipeLibrary()
    library.setDirectory(str(tmp_path))
    library.selectFamily("Family A")
    library.prepareRemoval("family")
    assert not library.confirmRemoval()
    assert first.exists() and second.exists()
    assert not library.status["canRestore"]
    assert "second move failure" in library.status["message"]


def test_named_folders_keep_original_shared_model_and_undo_nested_deletion(tmp_path):
    base = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile(uuid4().hex, uuid4().hex, "Bottle inspection"),
        specimen=SpecimenDetails("Bottle", "", "Family A", ""),
    )
    model = tmp_path / "source.xml"
    model.write_bytes(b"model")
    model.with_suffix(".bin").write_bytes(b"weights")
    legacy = tmp_path / "old-name.json"
    save_inspection_recipe(legacy, base, model, fixture_recipe().marker, 0.5)
    original = legacy.read_bytes()
    old_binding = load_recipe(legacy).detector
    library = RecipeLibrary()
    library.setDirectory(str(tmp_path))
    library.organizeLegacy()
    named = tmp_path / "Bottle inspection" / "Bottle inspection.json"
    assert named.is_file() and legacy.read_bytes() == original
    created = load_recipe(named)
    assert created.profile.name == named.parent.name == named.stem
    assert file_digest(named.parent / created.detector.model_file) == old_binding.model_sha256
    library.selectFamily("Family A")
    library.selectUut("Bottle")
    assert len(library.status["revisions"]) == 1
    library.selectRecipe(str(named.resolve()))
    library.prepareRemoval("recipe")
    assert len(library.status["pending"]["filenames"]) == 2
    assert library.confirmRemoval()
    assert not named.exists() and not legacy.exists()
    assert (named.parent / created.detector.model_file).exists()
    assert library.restoreLast()
    assert named.exists() and legacy.read_bytes() == original
    library.selectFamily("Family A")
    library.selectUut("Bottle")
    assert len(library.status["revisions"]) == 1
    library.organizeLegacy()
    assert not (tmp_path / "Bottle inspection (2)").exists()


def test_changed_legacy_is_not_hidden_by_organized_copy(tmp_path):
    base = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile(uuid4().hex, uuid4().hex, "Name / invalid:chars"),
        specimen=SpecimenDetails("A", "", "Family A", ""),
    )
    source = tmp_path / "legacy.json"
    save_recipe(source, base)
    library = RecipeLibrary()
    library.setDirectory(str(tmp_path))
    library.organizeLegacy()
    folders = [p for p in tmp_path.iterdir() if p.is_dir() and not p.name.startswith(".")]
    assert len(folders) == 1 and "/" not in folders[0].name and ":" not in folders[0].name
    assert load_recipe(folders[0] / (folders[0].name + ".json")).profile.name == folders[0].name
    save_recipe(source, replace(base, specimen=replace(base.specimen, batch="edited")))
    library.refresh()
    library.selectFamily("Family A")
    library.selectUut("A")
    assert len(library.status["revisions"]) == 2


def test_family_named_folders_handle_colliding_names_and_restore_all_files(tmp_path):
    base = StoredRecipe(
        "training",
        fixture_recipe(),
        640,
        480,
        profile=RecipeProfile(uuid4().hex, uuid4().hex, "Same recipe"),
        specimen=SpecimenDetails("Part", "", "Family A", ""),
    )
    original_paths = [tmp_path / "first.json", tmp_path / "second.json"]
    for path in original_paths:
        save_recipe(path, base)
    library = RecipeLibrary()
    library.setDirectory(str(tmp_path))
    library.organizeLegacy()
    library.selectFamily("Family A")
    library.selectUut("Part")
    entries = library.status["revisions"]
    assert {row["recipe"] for row in entries} == {"Same recipe", "Same recipe (2)"}
    named_paths = [Path(row["path"]) for row in entries]
    library.prepareRemoval("family")
    assert len(library.status["pending"]["filenames"]) == 4
    assert library.confirmRemoval()
    assert all(not path.exists() for path in original_paths + named_paths)
    assert library.restoreLast()
    assert all(path.is_file() for path in original_paths + named_paths)
    library.selectFamily("Family A")
    library.selectUut("Part")
    assert len(library.status["revisions"]) == 2
