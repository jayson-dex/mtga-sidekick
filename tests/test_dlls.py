import subprocess
import sys
from pathlib import Path

import pytest

from sidekick import dlls
from sidekick.dlls import import_unlocked


@pytest.mark.parametrize(
    "error, locked, calls", [(ImportError, 2, 3), (ImportError, 99, 5), (ModuleNotFoundError, 99, 1)]
)
def test_import_waits_for_a_locked_dll(monkeypatch, error, locked, calls):
    tried = []

    def load(name):
        tried.append(name)
        if len(tried) <= locked:
            raise error("DLL load failed")
        return "module"

    monkeypatch.setattr(dlls.importlib, "import_module", load)
    monkeypatch.setattr(dlls.time, "sleep", lambda seconds: None)
    if locked < 5:
        assert import_unlocked("tkinter", tries=5) == "module"
    else:
        with pytest.raises(error):
            import_unlocked("tkinter", tries=5)
    assert len(tried) == calls


def test_nothing_needs_a_dll_before_the_retries():
    """Importing overlay.py must not load any of them: a locked one would end the program."""
    code = "import sys, overlay; from sidekick.dlls import DLLS; print([n for n in DLLS if n in sys.modules])"
    root = Path(__file__).parent.parent
    found = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, check=True)
    assert found.stdout.strip() == "[]"
