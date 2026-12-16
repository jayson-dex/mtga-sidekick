import pytest

from sidekick import downloads, window
from sidekick.window import DOCK_WIDTH, dock, drag, grabbed, import_unlocked, load_layout, save_layout, upper_height

DEFAULT = (None, 10, 0.5, 97, False, False)


@pytest.mark.parametrize("box", [None, (-300, 40, 700, 300)])
def test_layout_is_remembered(tmp_path, monkeypatch, box):
    monkeypatch.setattr(downloads, "DATA", str(tmp_path / "data"))
    assert load_layout() == DEFAULT
    save_layout(box, 14, 0.3, 40, True, True)
    assert load_layout() == (box, 14, 0.3, 40, True, True)


@pytest.mark.parametrize(
    "text, layout",
    [
        ("", DEFAULT),
        ("5", DEFAULT),
        ("{}", DEFAULT),
        ("[1, 2]", DEFAULT),
        ("[1, 2, null]", DEFAULT),
        ('{"box": [1, 2], "font": 12}', DEFAULT),
        ('{"box": 5, "font": 12}', DEFAULT),
        ("[700, 300, 14]", (None, 14, 0.5, 97, False, False)),  # written by version 0.0.4
        ('{"box": [5, 6, 1, 1], "font": 1}', ((5, 6, 200, 100), 6, 0.5, 97, False, False)),
        ('{"box": null, "font": 999, "split": 7}', (None, 30, 1, 97, False, False)),
        ('{"box": null, "font": 12, "opacity": 100}', (None, 12, 0.5, 97, False, False)),
        ('{"box": null, "font": 12, "opacity": -5}', (None, 12, 0.5, 0, False, False)),
        ('{"box": null, "font": 12, "opacity": null}', DEFAULT),
        ('{"box": null, "font": 12, "split": null}', DEFAULT),
    ],
)
def test_layout_file(tmp_path, monkeypatch, text, layout):
    monkeypatch.setattr(downloads, "DATA", str(tmp_path))
    (tmp_path / "window.json").write_text(text)
    assert load_layout() == layout


@pytest.mark.parametrize(
    "space, split, height", [(600, 0.5, 300), (600, 0, 40), (600, 1, 560), (44, 0.9, 22)]
)  # neither list can disappear
def test_upper_height(space, split, height):
    assert upper_height(space, split) == height


def test_dock():
    assert dock(0, 0, 1920, 1080) == (0, 216, DOCK_WIDTH, 648)
    assert dock(-1920, 50, 1600, 900) == (-1920, 230, DOCK_WIDTH, 540)  # Arena in a window on a second monitor
    assert dock(0, 0, 160, 100) == (0, 20, DOCK_WIDTH, 100)


@pytest.mark.parametrize(
    "x, y, side",
    [
        (200, 12, (0, 0)),
        (2, 150, (-1, 0)),
        (398, 150, (1, 0)),
        (200, 2, (0, -1)),
        (200, 298, (0, 1)),
        (2, 2, (-1, -1)),
        (398, 2, (1, -1)),
        (2, 298, (-1, 1)),
        (398, 298, (1, 1)),
        (390, 298, (1, 1)),
    ],
)
def test_grabbed_edge(x, y, side):
    assert grabbed(x, y, 400, 300) == side


def test_drag():
    box = (100, 100, 400, 300)
    assert drag(box, (0, 0), 10, -20) == (110, 80, 400, 300)
    assert drag(box, (1, 0), 10, 20) == (100, 100, 410, 300)
    assert drag(box, (1, 1), 10, 20) == (100, 100, 410, 320)
    assert drag(box, (-1, -1), 10, 20) == (110, 120, 390, 280)  # the opposite corner stays put
    assert drag(box, (-1, -1), 999, 999) == (300, 300, 200, 100)  # also at the smallest size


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

    monkeypatch.setattr(window.importlib, "import_module", load)
    monkeypatch.setattr(window.time, "sleep", lambda seconds: None)
    if locked < 5:
        assert import_unlocked("tkinter", tries=5) == "module"
    else:
        with pytest.raises(error):
            import_unlocked("tkinter", tries=5)
    assert len(tried) == calls
