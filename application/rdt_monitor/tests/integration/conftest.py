"""Keep GUI regression runs independent of the operator's workstation settings."""

import pytest


@pytest.fixture(autouse=True)
def isolated_monitor_preferences(tmp_path, monkeypatch):
    """Give each test its own persistent settings shared by that test's windows."""
    settings_type = pytest.importorskip("PySide6.QtCore").QSettings
    import rdt_monitor.presentation as presentation

    settings = settings_type(str(tmp_path / "monitor-preferences.ini"), settings_type.IniFormat)
    monkeypatch.setattr(presentation, "QSettings", lambda *args: settings)
