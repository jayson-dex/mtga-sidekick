import winreg

import pytest

from sidekick import tray


@pytest.fixture
def registry(monkeypatch):
    """Keys of its own, so that tests leave the real autostart alone."""
    root = r"Software\MTGA Sidekick tests"
    monkeypatch.setattr(tray, "RUN", root + r"\Run")
    monkeypatch.setattr(tray, "APPROVED", root + r"\Approved")
    yield
    for path in (tray.RUN, tray.APPROVED, root):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass


def test_autostart(registry):
    assert tray.autostart()  # Windows has no entry until it is turned off once
    tray.toggle_autostart()
    assert not tray.autostart()
    tray.toggle_autostart()
    assert tray.autostart()


def test_update_keeps_autostart_off(registry):
    assert not tray.installed()
    tray.set_autostart(False)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, tray.RUN) as key:  # what the installer does
        winreg.SetValueEx(key, tray.NAME, 0, winreg.REG_SZ, "sidekick.exe")
    assert tray.installed()
    assert not tray.autostart()


def test_turned_off_in_task_manager(registry):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, tray.APPROVED) as key:
        winreg.SetValueEx(key, tray.NAME, 0, winreg.REG_BINARY, bytes.fromhex("030000001234567890abcdef"))
    assert not tray.autostart()
