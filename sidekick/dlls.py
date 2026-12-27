"""Loads the DLLs Sidekick needs before anything else does. Must not import other modules that need one."""

import importlib
import time

# Python's own come first: http.client goes without HTTPS until a restart if it can't load _ssl.
DLLS = "_socket", "select", "_ssl", "_ctypes", "_sqlite3", "tkinter", "PIL._imaging", "PIL._imagingtk"


def import_unlocked(name, tries=30):
    """Import a module with a DLL. Another program, like a virus scanner after an update or while Windows starts, can
    lock that for a moment."""
    for left in reversed(range(tries)):
        try:
            return importlib.import_module(name)
        except ModuleNotFoundError:
            raise
        except ImportError:
            if not left:
                raise
            time.sleep(1)


def load_dlls():
    for name in DLLS:
        import_unlocked(name)
