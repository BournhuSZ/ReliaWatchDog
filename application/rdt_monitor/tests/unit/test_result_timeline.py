"""Timeline bounds and complete live CSV export."""

import csv

import pytest

from rdt_monitor.result_timeline import ResultTimeline


def test_timeline_retains_500_points_but_exports_complete_session(tmp_path):
    timeline = ResultTimeline(tmp_path)
    for cycle in range(505):
        timeline.append(
            dict(
                run="run-1",
                cycle=cycle,
                verdict="Defect detected" if cycle == 3 else "No defect detected",
                score=0.9 if cycle == 3 else 0.1,
                specimen="UUT, 1",
            )
        )
    assert len(timeline.rows) == 500 and timeline.rows[0]["cycle"] == 5
    destination = tmp_path / "export.csv"
    timeline.export(destination)
    with destination.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 505
    assert rows[3]["verdict"] == "Defect detected" and rows[3]["specimen"] == "UUT, 1"
    assert rows[3]["recorded_utc"].endswith("+00:00")
    with pytest.raises(ValueError, match="different filename"):
        timeline.export(timeline.path)


def test_timeline_surfaces_recording_failure(tmp_path):
    blocked = tmp_path / "not-a-folder"
    blocked.write_text("blocked")
    timeline = ResultTimeline(blocked)
    timeline.append(dict(cycle=1, verdict="Uninspected"))
    assert timeline.status["error"] and timeline.count == 1
    with pytest.raises(ValueError, match="recording failed"):
        timeline.export(tmp_path / "export.csv")
