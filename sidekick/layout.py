"""Where the overlay goes and how big it is: saved layout, docking, dragging, and the cards on Arena's draft screen."""

import json
import os
import winreg
from collections import Counter
from math import floor

from sidekick import downloads

EDGE, CORNER = 6, 16  # pixels: how thick the edges are, and how far a corner reaches along them
MIN_WIDTH, MIN_HEIGHT = 200, 100
DOCK_WIDTH = 320
MIN_PANE = 40  # pixels of either list that always stay visible
MIN_FONT, MAX_FONT = 6, 30
MAX_OPACITY = 97  # percent; at 100 tkinter would replace the window, and its handle with it


def load_layout():
    """-> (box, font size, split, opacity, detailed, ignore_any, on_cards) as the user left them.
    box: (x, y, width, height), or None if attached to Arena. split: the upper list's share of the height.
    opacity: of the background behind the lists, in percent. detailed, ignore_any: see render().
    on_cards: show win rates on the cards in Arena's draft screen."""
    try:
        with open(os.path.join(downloads.DATA, "window.json"), encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, list):  # [width, height, font], up to version 0.0.4
            _, _, font = saved
            box, split, opacity, detailed, ignore_any, on_cards = None, 0.5, MAX_OPACITY, False, False, True
        else:
            box, font, split = saved["box"], saved["font"], saved.get("split", 0.5)
            opacity, detailed = saved.get("opacity", MAX_OPACITY), bool(saved.get("detailed", False))
            ignore_any, on_cards = bool(saved.get("ignore_any", False)), bool(saved.get("on_cards", True))
        font, split = max(MIN_FONT, min(int(font), MAX_FONT)), max(0.0, min(float(split), 1.0))
        opacity = max(0, min(int(opacity), MAX_OPACITY))
        if box is not None:
            x, y, width, height = map(int, box)
            box = x, y, max(MIN_WIDTH, width), max(MIN_HEIGHT, height)
    except (OSError, ValueError, TypeError, KeyError):
        return None, 10, 0.5, MAX_OPACITY, False, False, True
    return box, font, split, opacity, detailed, ignore_any, on_cards


def save_layout(box, font, split, opacity, detailed, ignore_any, on_cards):
    os.makedirs(downloads.DATA, exist_ok=True)
    with open(os.path.join(downloads.DATA, "window.json"), "w", encoding="utf-8") as f:
        layout = {"box": box, "font": font, "split": split, "opacity": opacity}
        json.dump({**layout, "detailed": detailed, "ignore_any": ignore_any, "on_cards": on_cards}, f)


def upper_height(space, split):
    """Pixels for the upper list, out of the space both lists share."""
    least = min(MIN_PANE, space // 2)
    return max(least, min(round(space * split), space - least))


def dock(x, y, width, height):
    """Where the attached overlay goes in Arena's area: on the left, in the middle 60% of the height."""
    return x, y + height // 5, DOCK_WIDTH, max(MIN_HEIGHT, height * 3 // 5)


def deck_on_side(settings):
    """Is the deck to the right of the pack on Arena's draft screen, instead of below it?
    settings: {name: value} Arena saved, like {"<account>.DeckBuilder.ColumnView_h123": 1}"""
    # shortcut: takes the account with the most settings, upgrade if the log ever says who is logged in
    accounts = Counter(name.split(".")[0] for name in settings)
    views = {name.split(".")[0]: value for name, value in settings.items() if ".DeckBuilder.ColumnView_h" in name}
    return bool(views) and views[max(views, key=accounts.get)] == 0


def arena_settings():
    """What Arena saved in the registry, see deck_on_side(). It writes changes right away."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Wizards Of The Coast\MTGA") as key:
            return {
                name: value for name, value, _ in (winreg.EnumValue(key, i) for i in range(winreg.QueryInfoKey(key)[1]))
            }
    except OSError:
        return {}


# Arena's draft screen with the deck below and on the side: cards per row, the first one's label, steps to the next.
# All relative to the window's height; left is from its middle.
# shortcut: fixed numbers, measured in December 2026, measure again if Arena changes its draft screen
DRAFT_GRIDS = (8, -0.5222, 0.3292, 0.1481, 0.185), (5, -0.55, 0.392, 0.1815, 0.2481)


def card_slots(width, height, count, side=False):
    """The middle of the artist line at the bottom of each card on Arena's draft screen, in a window of this size.
    A label there hides no rules text, and not the tag Arena puts on top of the selected card.
    side: see deck_on_side(). With the deck below, empty for windows narrower than 16:9: not measured."""
    if not side and width < 1.7 * height:
        return []
    per_row, left, top, step_x, step_y = DRAFT_GRIDS[side]
    return [
        (round(width / 2 + height * (left + step_x * (n % per_row))), round(height * (top + step_y * (n // per_row))))
        for n in range(count)
    ]


def card_under(x, y, width, height, count, side=False):
    """Index of the card at this point of the window, None if there is none. The gaps count as part of the cards."""
    per_row, left, top, step_x, step_y = DRAFT_GRIDS[side]
    column = floor(((x - width / 2) / height - left) / step_x + 0.5)
    row = floor((y / height - top - 0.01) / step_y) + 1  # a card ends 1% below the middle of its label
    n = row * per_row + column
    return n if 0 <= column < per_row and row >= 0 and n < count else None


def grabbed(x, y, width, height):
    """Which edges the mouse is on: (-1 left or 1 right, -1 top or 1 bottom), 0 for neither."""
    if EDGE <= x < width - EDGE and EDGE <= y < height - EDGE:
        return 0, 0
    return (-1 if x < CORNER else x >= width - CORNER), (-1 if y < CORNER else y >= height - CORNER)


def drag(box, side, dx, dy):
    """The new (x, y, width, height) after dragging the edges in side, or the whole window if there are none."""
    x, y, width, height = box
    if side == (0, 0):
        return x + dx, y + dy, width, height
    new_width = max(MIN_WIDTH, width + side[0] * dx)
    new_height = max(MIN_HEIGHT, height + side[1] * dy)
    return (
        x + width - new_width if side[0] < 0 else x,
        y + height - new_height if side[1] < 0 else y,
        new_width,
        new_height,
    )
