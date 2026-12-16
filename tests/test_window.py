import pytest

from sidekick import downloads, window
from sidekick.window import (
    DOCK_WIDTH,
    card_slots,
    card_under,
    deck_on_side,
    dock,
    drag,
    grabbed,
    import_unlocked,
    load_layout,
    save_layout,
    upper_height,
)

DEFAULT = (None, 10, 0.5, 97, False, False, True)


@pytest.mark.parametrize("box", [None, (-300, 40, 700, 300)])
def test_layout_is_remembered(tmp_path, monkeypatch, box):
    monkeypatch.setattr(downloads, "DATA", str(tmp_path / "data"))
    assert load_layout() == DEFAULT
    save_layout(box, 14, 0.3, 40, True, True, False)
    assert load_layout() == (box, 14, 0.3, 40, True, True, False)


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
        ("[700, 300, 14]", (None, 14, 0.5, 97, False, False, True)),  # written by version 0.0.4
        ('{"box": [5, 6, 1, 1], "font": 1}', ((5, 6, 200, 100), 6, 0.5, 97, False, False, True)),
        ('{"box": null, "font": 999, "split": 7}', (None, 30, 1, 97, False, False, True)),
        ('{"box": null, "font": 12, "opacity": 100}', (None, 12, 0.5, 97, False, False, True)),
        ('{"box": null, "font": 12, "opacity": -5}', (None, 12, 0.5, 0, False, False, True)),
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


def test_card_slots():
    slots = card_slots(2560, 1440, 14)
    assert len(slots) == 14
    assert slots[0] == (528, 474)
    assert slots[7][1] == slots[0][1]  # 8 in a row
    assert slots[8] == (slots[0][0], 740)
    assert card_slots(1280, 720, 1) == [(264, 237)]
    assert card_slots(3440, 1440, 1) == [(528 + 440, 474)]  # ultrawide: the same in the middle
    assert card_slots(1920, 1200, 14) == []
    assert card_slots(2560, 1440, 0) == []


def test_card_slots_with_the_deck_on_the_side():
    slots = card_slots(1920, 1080, 14, side=True)
    assert slots[0] == (366, 423)
    assert slots[4] == (1150, 423)  # 5 in a row
    assert slots[5] == (366, 691)
    assert slots[10] == (366, 959)
    assert card_slots(1280, 960, 1, side=True) == [(112, 376)]


@pytest.mark.parametrize("side", [False, True])
def test_card_under_the_mouse(side):
    for n, (x, y) in enumerate(card_slots(1920, 1080, 14, side)):
        assert card_under(x, y, 1920, 1080, 14, side) == n  # on the label
        assert card_under(x, y - 170, 1920, 1080, 14, side) == n  # at the top of the card
    x, y = card_slots(1920, 1080, 15, side)[14]
    assert card_under(x, y, 1920, 1080, 14, side) is None  # the pack has no card there
    assert card_under(10, 300, 1920, 1080, 14, side) is None
    assert card_under(1900, 300, 1920, 1080, 14, side) is None
    assert card_under(960, 60, 1920, 1080, 14, side) is None
    assert card_under(960, 1070, 1920, 1080, 14, side) is None


def test_deck_on_side():
    view = "A.DeckBuilder.ColumnView_h12"
    assert deck_on_side({view: 0})
    assert not deck_on_side({view: 1})
    assert not deck_on_side({"Screenmanager Resolution Width_h1": 1920})  # never used, or nothing saved
    assert not deck_on_side({})
    assert deck_on_side({"B.DeckBuilder.ColumnView_h3": 1, view: 0, "A.Draft.HasSeenVaultPopup_h4": 1})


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
