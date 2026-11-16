"""Recorded model training provenance, independent of file-copy timestamps."""

import json
from datetime import datetime
from pathlib import Path

from rdt_monitor.recipes import file_digest


def training_time(model: Path) -> str:
    """Read a timezone-aware training completion time for matching model files.

    Args:
        model (Path): Exported OpenVINO XML file.

    Returns:
        str: ISO training time, or an empty string for missing/invalid provenance.
    """
    try:
        content = (model.parent / "training-info.json").read_bytes()
        if len(content) > 16384:
            return ""
        data = json.loads(content)
        timestamp = datetime.fromisoformat(data["trained_at"])
        if timestamp.tzinfo is None:
            return ""
        if data["model_sha256"] != file_digest(model):
            return ""
        if data["weights_sha256"] != file_digest(model.with_suffix(".bin")):
            return ""
        return timestamp.isoformat()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return ""
