import pytest

from sidekick import downloads
from sidekick.window import drag, grabbed, load_layout, save_layout

DEFAULT = (540, 500, 10)


def test_layout_is_remembered(tmp_path, monkeypatch):
    monkeypatch.setattr(downloads, "DATA", str(tmp_path / "data"))
    assert load_layout() == DEFAULT
    save_layout(700, 300, 14)
    assert load_layout() == (700, 300, 14)


@pytest.mark.parametrize("text, layout", [
    ("", DEFAULT), ("5", DEFAULT), ("[1, 2]", DEFAULT), ("[null, 2, 3]", DEFAULT),
    ("[1, 1, 1]", (200, 100, 6)), ("[700, 300, 999]", (700, 300, 30))])
def test_damaged_layout_file(tmp_path, monkeypatch, text, layout):
    monkeypatch.setattr(downloads, "DATA", str(tmp_path))
    (tmp_path / "window.json").write_text(text)
    assert load_layout() == layout


@pytest.mark.parametrize("x, y, side", [
    (200, 12, (0, 0)), (2, 150, (-1, 0)), (398, 150, (1, 0)), (200, 2, (0, -1)), (200, 298, (0, 1)),
    (2, 2, (-1, -1)), (398, 2, (1, -1)), (2, 298, (-1, 1)), (398, 298, (1, 1)), (390, 298, (1, 1))])
def test_grabbed_edge(x, y, side):
    assert grabbed(x, y, 400, 300) == side


def test_drag():
    box = (100, 100, 400, 300)
    assert drag(box, (0, 0), 10, -20) == (110, 80, 400, 300)
    assert drag(box, (1, 0), 10, 20) == (100, 100, 410, 300)
    assert drag(box, (1, 1), 10, 20) == (100, 100, 410, 320)
    assert drag(box, (-1, -1), 10, 20) == (110, 120, 390, 280)  # the opposite corner stays put
    assert drag(box, (-1, -1), 999, 999) == (300, 300, 200, 100)  # also at the smallest size
