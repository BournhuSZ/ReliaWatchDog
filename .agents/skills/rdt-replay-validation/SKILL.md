---
name: rdt-replay-validation
description: Validate ReliaWatchDog RDT monitor behavior with deterministic replay, fake camera input, and its PySide6/QML pytest suite. Use for setup confirmation, cycle counts, obvious-defect verdicts, inspection evidence, and simulated faults. Covers future power and RDT stop scenarios once their interfaces exist.
---

# RDT Replay Validation

From the ReliaWatchDog repository root, use the monitor project under `application/rdt_monitor`. Manage Python with `uv`. Start with the affected test path and look at the relevant fixture before changing or extending it.

| Behavior | Existing tests under `application/rdt_monitor/tests/` |
| --- | --- |
| Marker transitions, timing, gaps, or count | `unit/test_synchronization.py`, `unit/test_replay.py`, `unit/test_source_controller.py` |
| Recording selection, configuration, playback, or replay UI | `integration/test_qml_replay.py` |
| Setup confirmation, live verdict, and restart | `integration/test_qml_setup.py`, `integration/test_qml_operation.py` |
| Evidence, model output, and queue or stop failures | `unit/test_live.py`, `unit/test_controller.py`, `unit/test_result_timeline.py` |

For example, run the replay integration checks on Windows:

```powershell
uv run --project application/rdt_monitor --group dev python -m pytest -c application/rdt_monitor/pyproject.toml --confcutdir=application/rdt_monitor/tests application/rdt_monitor/tests/integration/test_qml_replay.py -q
```

Swap the last path for the focused files or node IDs. When checking visual layout or native dialogs, follow the native Windows Qt procedure in the monitor README. Report skips or missing dependencies, including any OpenVINO checks omitted because the `inference` extra is unavailable.

## Replay and inspection

- Use `SyntheticSource` or an approved local recording to exercise counting. Inject `ReplayPipeline(..., realtime=False)` as in the integration fixtures when real playback timing is irrelevant. Check the exact count, initial acquisition, a completed marker cycle, and any relevant ambiguous frame, gap, or end-of-stream behavior.
- The QML Diagnostics replay path counts cycles and keeps a neutral inspection verdict. Exercise defect alerts, the matching cycle/frame IDs, and committed evidence through the existing fake camera and detector fixtures in the live inspection tests. Use temporary recipe and results directories.
- Check that selecting or cancelling setup does not start a run. For fault scenarios, distinguish observed, inspected, and uninspected cycles. A missing result or failed evidence write must never appear as a normal inspection.

## Phase 2 simulation

Check the current source for a power input or RDT command interface before planning coverage. If an interface is absent, report that gap. When an interface exists, exercise it with fakes: valid, stale, or missing power readings; command acknowledgment; confirmed machine state; and a timeout. Treat a request, acknowledgment, and confirmed stop as separate events. This workflow uses simulated adapters and does not open a hardware connection or issue commands to the station.

Report the fixtures and test cases exercised, expected versus observed counts or verdicts, and which acceptance checks still require a supervised station trial. Replay and fake camera results validate software behavior; real lighting, camera timing, and machine response require station evidence.
