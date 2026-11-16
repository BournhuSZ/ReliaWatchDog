"""Timing calibration uses complete clear marker cycles, not detector scores."""

import pytest

from rdt_monitor.timing_calibration import TimingCalibration


def test_three_demonstrated_cycles_estimate_camera_rate_and_timing():
    calibration = TimingCalibration()
    states = ["present"] * 30 + (["absent"] * 15 + ["present"] * 30) * 3
    for i, state in enumerate(states):
        calibration.observe(i, i / 30, state)
    values = calibration.recommend()
    assert values["fps"] == 30
    assert values["stable"] == 2
    assert 0.2 <= values["gap"] < 0.4
    assert values["timeout"] >= 4


def test_uncertain_marks_and_duplicates_cannot_establish_cycles():
    calibration = TimingCalibration()
    for i in range(150):
        calibration.observe(i, i / 30, "present" if i % 2 else "uncertain")
        calibration.observe(i, i / 30, "absent")
    with pytest.raises(ValueError, match="3 complete cycles"):
        calibration.recommend()
    with pytest.raises(ValueError, match="interrupted"):
        calibration.observe(200, 10, "present")
