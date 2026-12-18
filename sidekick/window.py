"""The overlay window: follows Arena's log and draws on top of the game."""

import importlib
import json
import os
import sqlite3
import sys
import threading
import time
import winreg
from collections import Counter
from itertools import pairwise
from math import floor

from sidekick import VERSION, downloads
from sidekick.cards import CardDB
from sidekick.changelog import mark_seen, whats_new
from sidekick.downloads import Images, Updater, log_error
from sidekick.game import PAIRS, Game
from sidekick.render import Average, rating_text, render, render_badges

LOG = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Wizards Of The Coast\MTGA\Player.log")
EDGE, CORNER = 6, 16  # pixels: how thick the edges are, and how far a corner reaches along them
MIN_WIDTH, MIN_HEIGHT = 200, 100
DOCK_WIDTH = 320
MIN_PANE = 40  # pixels of either list that always stay visible
MIN_FONT, MAX_FONT = 6, 30
MAX_OPACITY = 97  # percent; at 100 tkinter would replace the window, and its handle with it


class Tail:
    """Reads new complete lines. Reopens each time: an open handle would stop Arena rotating its log."""

    def __init__(self, path):
        self.path, self.pos, self.rest = path, 0, b""

    def lines(self):
        try:
            with open(self.path, "rb") as f:
                if f.seek(0, 2) < self.pos:
                    self.pos, self.rest = 0, b""
                f.seek(self.pos)
                data = f.read()
                self.pos = f.tell()
        except OSError:
            return []
        *done, self.rest = (self.rest + data).split(b"\n")
        return [d.decode("utf-8", "replace") for d in done]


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


def import_unlocked(name, tries=30):
    """Import a module with a DLL. Another program, like a virus scanner after an update, can lock that for a moment."""
    for left in reversed(range(tries)):
        try:
            return importlib.import_module(name)
        except ModuleNotFoundError:
            raise
        except ImportError:
            if not left:
                raise
            time.sleep(1)


def run_overlay(demo=None):
    """demo: lists like render() returns, to show all the time instead of following Arena.
    It runs next to an overlay that already runs."""
    for name in ("tkinter", "PIL._imaging", "PIL._imagingtk"):
        import_unlocked(name)
    import ctypes
    import tkinter as tk
    from ctypes import wintypes
    from tkinter.font import Font

    from PIL import Image, ImageTk

    from sidekick.controls import Slider, Switch
    from sidekick.pane import Pane
    from sidekick.rows import DIM, GOLD, INK, PANEL, TEXT, pip, rating_color
    from sidekick.tray import start_tray

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    ERROR_ALREADY_EXISTS = 183
    kernel32.CreateMutexW(None, False, "MTGA Sidekick")  # held until this process ends
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS and not demo:
        return
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    news = whats_new()  # first, because the updater may create DATA
    game, tail, shown, folded, updater = None, None, False, False, Updater()

    bar = tk.Tk()  # title, edges and the divider between the lists, around holes
    font, small, pips = Font(bar, family="Bahnschrift"), Font(bar, family="Bahnschrift"), {}
    # The lists, in those holes; they let clicks through to Arena. Upper: the opponent or a draft. Lower: your deck.
    panes = upper, lower = Pane(bar, font, small, pips), Pane(bar, font, small, pips)
    back = tk.Toplevel(bar, bg=PANEL)  # the lists' background; they only draw what is on it, so that stays readable
    preview = tk.Toplevel(bar)  # card image next to the line under the mouse
    menu = tk.Toplevel(bar)  # settings, below their button
    badges = tk.Toplevel(bar)  # win rates on the cards in Arena's draft screen
    picker = tk.Toplevel(bar)  # the color pair to rate a draft by, below the draft list's heading
    # Over that heading, nearly invisible but taking clicks, which the list lets through to Arena. Opens the picker.
    pair_spot = tk.Toplevel(bar, cursor="hand2")
    for w in (bar, upper.window, lower.window, back, badges, preview, menu, picker, pair_spot):
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 1 if w in (preview, menu, picker) else 0.01 if w is pair_spot else 0.97)
    EDGE_COLOR, HOVER, FRAME = "#121824", "#2A3448", "#7A6840"
    UI_FONT, UI_BOLD = ("Bahnschrift", 10), ("Bahnschrift", 10, "bold")
    LINE = 1  # pixels: the frame around the overlay and the settings
    HOLE = "#010203"  # Windows doesn't draw this color and lets clicks on it through
    for w, color in ((bar, EDGE_COLOR), (menu, PANEL), (picker, PANEL)):
        w.configure(bg=color, highlightthickness=LINE, highlightbackground=FRAME, highlightcolor=FRAME)
    bar.attributes("-transparentcolor", HOLE)
    badges.attributes("-transparentcolor", HOLE)
    badge_canvas = tk.Canvas(badges, bg=HOLE, highlightthickness=0)
    badge_canvas.pack(fill="both", expand=True)
    badge_font, badges_shown, badge_alone = Font(bar, family="Bahnschrift", weight="bold"), (), None
    title = tk.Frame(bar, bg=EDGE_COLOR)
    title.pack(fill="x")
    hole = tk.Frame(bar, bg=HOLE)
    hole.pack(fill="both", expand=True)
    divider = tk.Frame(hole, bg=EDGE_COLOR, cursor="size_ns")  # only there with a lower list
    heading = tk.Label(divider, bg=EDGE_COLOR, fg=TEXT, font=UI_FONT, padx=8, pady=4, anchor="w")
    heading.pack(side="left")
    grip = tk.Label(divider, text="\ue76f", bg=EDGE_COLOR, fg=DIM, font=("Segoe MDL2 Assets", 9), padx=8)
    grip.pack(side="right", padx=(0, CORNER))

    def arena_area():
        """(x, y, width, height) of Arena's window without its frame, or of the screen if there is none."""
        arena, rect, corner = user32.FindWindowW("UnityWndClass", "MTGA"), wintypes.RECT(), wintypes.POINT()
        if user32.GetClientRect(arena, ctypes.byref(rect)) and rect.bottom:
            user32.ClientToScreen(arena, ctypes.byref(corner))
            return corner.x, corner.y, rect.right, rect.bottom
        return 0, 0, bar.winfo_screenwidth(), bar.winfo_screenheight()

    box, size, split, opacity, detailed, ignore_any, on_cards = load_layout()
    # A box on no monitor, like one that was unplugged, would leave the overlay out of reach.
    attached = not box or not user32.MonitorFromRect(
        ctypes.byref(wintypes.RECT(box[0], box[1], box[0] + box[2], box[1] + CORNER)), 0
    )
    if attached:
        box = dock(*arena_area())
    control = Font(bar, font=UI_FONT).metrics("linespace")  # their height; grows with Windows' display scaling

    def add_label(row, text):
        label = tk.Label(menu, text=text, bg=PANEL, fg=TEXT, font=UI_FONT, bd=0)
        label.grid(row=row, column=0, sticky="w", padx=(control, 2 * control), pady=control // 2)
        return label

    def add_slider(row, text, low, high, value, unit, command):
        def change(value):
            number.configure(text=f"{value}{unit}")
            command(value)

        add_label(row, text)
        slider = Slider(menu, low, high, value, control, change)
        slider.grid(row=row, column=1)
        number = tk.Label(menu, text=f"{value}{unit}", bg=PANEL, fg=DIM, font=UI_FONT, width=4, anchor="e")
        number.grid(row=row, column=2, padx=(0, control))
        return slider

    def add_switch(row, text, on):
        label = add_label(row, text)
        label.grid(columnspan=2)
        switch = Switch(menu, on, control)
        switch.grid(row=row, column=2, sticky="e", padx=(0, control))
        label.configure(cursor="hand2")
        label.bind("<Button-1>", switch.toggle)
        return switch

    size_slider = add_slider(0, "Text size", MIN_FONT, MAX_FONT, size, "", lambda value: set_size(value))
    opacity_slider = add_slider(1, "Background opacity", 0, MAX_OPACITY, opacity, "%", lambda value: set_opacity(value))
    detailed_on = add_switch(2, "Detailed draw odds", detailed)
    ignore_any_on = add_switch(3, "Ignore any-color mana in hand guesses", ignore_any)
    on_cards_on = add_switch(4, "Win rates on cards in drafts", on_cards)
    menu.configure(pady=control // 2)
    update_button = tk.Label(
        menu, bg="#1b5e20", fg="white", font=UI_BOLD, padx=8, pady=6, cursor="hand2"
    )  # gridded once there is an update
    menu_open = picker_open = mouse_down = False
    spot = None  # where pair_spot is: (x, y, width, height), or None while hidden
    auto = tk.Canvas(picker, bg=PANEL, highlightthickness=0, cursor="hand2", height=control * 3 // 2)
    auto.grid(row=0, column=0, columnspan=5, sticky="w", padx=control // 2, pady=(control // 2, 0))
    choices, choice_pips = {}, {}  # pips of their own: set_size() clears the lists'
    for n, choice in enumerate(PAIRS):
        canvas = tk.Canvas(
            picker, bg=PANEL, highlightthickness=0, cursor="hand2", width=3 * control, height=control * 3 // 2
        )
        canvas.grid(
            row=1 + n // 5, column=n % 5, padx=(control // 2 if n % 5 == 0 else 0, control // 2 if n % 5 == 4 else 0)
        )
        choices[choice] = canvas
    picker.configure(pady=control // 4)
    NAME = f"MTGA Sidekick {VERSION or '(local build)'}"

    def name():
        return "What's new" if news else NAME

    handle = tk.Label(title, text=name(), bg=EDGE_COLOR, fg=TEXT, font=UI_FONT, padx=8, anchor="w")

    def add_button(command, hint):
        """hint: returns what a click does, shown in the title while the mouse is on the button."""
        button = tk.Label(title, bg=EDGE_COLOR, fg=DIM, font=("Segoe MDL2 Assets", 9), padx=8, pady=6, cursor="hand2")

        def click(e):
            command()
            handle.configure(text=hint())

        def enter(e):
            button.configure(bg=HOVER, fg=TEXT)
            handle.configure(text=hint())

        def leave(e):
            button.configure(bg=EDGE_COLOR, fg=DIM)
            handle.configure(text=name())

        button.bind("<Button-1>", click)
        button.bind("<Enter>", enter)
        button.bind("<Leave>", leave)
        return button

    SETTINGS, DETACH, ATTACH, MINUS, PLUS = "\ue713", "\ue8a7", "\ue90c", "\ue738", "\ue710"
    fold_button = add_button(lambda: fold(), lambda: "Expand" if folded else "Fold")
    attach_button = add_button(lambda: attach(), lambda: "Detach" if attached else "Attach to the left side")
    settings_button = add_button(lambda: show_menu(not menu_open), lambda: "Settings")
    settings_button.configure(text=SETTINGS)
    update_dot = tk.Frame(title, bg="#6DB07A", width="4p", height="4p")  # not a child: hover paints over those
    update_dot.bindtags(settings_button.bindtags())  # the mouse on it counts as on the button
    fold_button.pack(side="right", fill="y", padx=(0, CORNER))  # leaves the corner free to grab
    attach_button.pack(side="right", fill="y")
    settings_button.pack(side="right", fill="y")
    handle.pack(side="left", fill="both", expand=True)  # last: the first to shrink in a narrow window
    news_button = tk.Label(
        title,
        text="Close",
        bg=GOLD,
        fg=INK,
        font=UI_BOLD,
        padx=12,
        cursor="hand2",
    )
    if news:
        news_button.pack(side="right", fill="y", before=handle)
    picture = tk.Label(preview, bd=0)
    picture.pack()
    images, pictures = Images(), {}

    buttons = fold_button, attach_button, settings_button, update_dot, news_button

    def edge():
        return LINE if attached else EDGE  # only a detached overlay can be resized

    def set_lists(upper_lines, lower_lines):
        """lower_lines: the first is the heading on the divider; without any, the upper list gets all the room."""
        had_lower = bool(lower.lines)
        upper.set_lines(upper_lines)
        lower.set_lines(lower_lines[1:])
        if lower_lines:
            heading.configure(text=lower_lines[0][0])
        if had_lower != bool(lower.lines):
            show(shown)

    def set_size(value):
        font.configure(size=int(value))  # the labels follow their font
        small.configure(size=round(int(value) * 0.7))
        pips.clear()
        for pane in panes:
            pane.redraw()

    def set_opacity(value):
        back.attributes("-alpha", int(value) / 100)

    def top():
        """Where the title ends."""
        return LINE + title.winfo_reqheight()

    def room():
        """Pixels below the title for the lists and the divider."""
        return box[3] - top() - edge()

    def space():
        return room() - divider.winfo_reqheight()

    def place():
        x, y, width, height = box
        fold_button.configure(text=PLUS if folded else MINUS)
        attach_button.configure(text=DETACH if attached else ATTACH)
        hole.pack_configure(padx=edge() - LINE, pady=(0, edge() - LINE))
        bar.geometry(f"{width}x{top() + LINE if folded else height}+{x}+{y}")
        left, inner = x + edge(), width - 2 * edge()
        back.geometry(f"{inner}x{room()}+{left}+{y + top()}")
        if lower.lines:
            first = upper_height(space(), split)
            divider.place(x=0, y=first, relwidth=1)
            upper.place(left, y + top(), inner, first)
            lower.place(left, y + height - edge() - space() + first, inner, space() - first)
        else:
            divider.place_forget()
            upper.place(left, y + top(), inner, room())

    def side(e):
        if attached or folded or e.widget in buttons:
            return 0, 0
        return grabbed(e.x_root - box[0], e.y_root - box[1], *box[2:])

    def press(e):
        grab.clear()
        if e.widget in (divider, heading, grip):
            grab.update(y=e.y_root, first=upper_height(space(), split))
        elif not attached and e.widget not in buttons:
            grab.update(x=e.x_root, y=e.y_root, box=box, side=side(e))

    def motion(e):
        nonlocal box, split
        if "first" in grab:
            split = upper_height(space(), (grab["first"] + e.y_root - grab["y"]) / space()) / space()
            place()
        elif grab:
            box = drag(grab["box"], grab["side"], e.x_root - grab["x"], e.y_root - grab["y"])
            place()

    def release(e):
        try:
            saved_box = None if attached else box
            sliders = size_slider.get(), split, opacity_slider.get()
            save_layout(saved_box, *sliders, detailed_on.get(), ignore_any_on.get(), on_cards_on.get())
        except OSError:
            log_error()

    grab = {}
    CURSORS = {
        (0, 0): "",
        (-1, 0): "size_we",
        (1, 0): "size_we",
        (0, -1): "size_ns",
        (0, 1): "size_ns",
        (-1, -1): "size_nw_se",
        (1, 1): "size_nw_se",
        (1, -1): "size_ne_sw",
        (-1, 1): "size_ne_sw",
    }
    bar.bind("<Motion>", lambda e: bar.configure(cursor=CURSORS[side(e)]))
    bar.bind("<Button-1>", press)  # bar's bindings also get the events of everything in it
    bar.bind("<B1-Motion>", motion)
    for w in (bar, menu):
        w.bind("<ButtonRelease-1>", release)
    bar.bind("<MouseWheel>", lambda e: (lower if e.widget in (divider, heading, grip) else upper).scroll(-e.delta // 2))
    set_size(size)
    set_opacity(opacity)
    update_button.bind("<Button-1>", lambda e: updater.start())
    news_button.bind("<Button-1>", lambda e: close_news())
    pair_spot.bind("<Button-1>", lambda e: show_picker(not picker_open))
    auto.bind("<Button-1>", lambda e: choose(None))
    for choice, canvas in choices.items():
        canvas.bind("<Button-1>", lambda e, choice=choice: choose(choice))
    bar.update_idletasks()
    place()

    bar.update()
    EXSTYLE, LAYERED, TRANSPARENT, NOACTIVATE = -20, 0x80000, 0x20, 0x8000000
    SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
    windows = bar, upper.window, lower.window, back, badges, preview, menu, picker, pair_spot
    bar_hwnd, upper_hwnd, lower_hwnd, back_hwnd, badges_hwnd, preview_hwnd, menu_hwnd, picker_hwnd, spot_hwnd = (
        hwnds
    ) = [user32.GetParent(w.winfo_id()) for w in windows]
    through = NOACTIVATE | LAYERED | TRANSPARENT
    for hwnd in hwnds:
        flags = NOACTIVATE if hwnd in (bar_hwnd, menu_hwnd, picker_hwnd, spot_hwnd) else through
        user32.SetWindowLongW(hwnd, EXSTYLE, user32.GetWindowLongW(hwnd, EXSTYLE) | flags)
    NOSIZE, NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 1, 2, 0x10, 0x40
    for above, below in pairwise(hwnds[:4]):  # back goes below the bar and the lists
        user32.SetWindowPos(below, above, 0, 0, 0, 0, NOSIZE | NOMOVE | SWP_NOACTIVATE)

    def show_on_top(hwnd, on):
        """Show a window above the overlay's others, or hide it. ShowWindow() would leave it where it was, maybe below."""
        if on:
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, NOSIZE | NOMOVE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
        else:
            user32.ShowWindow(hwnd, SW_HIDE)

    def show(on):
        nonlocal shown
        shown = on
        # Not tk's deiconify(): it takes keyboard focus away from Arena.
        for hwnd, visible in (
            (bar_hwnd, on),
            (back_hwnd, on and not folded),
            (upper_hwnd, on and not folded),
            (lower_hwnd, on and not folded and bool(lower.lines)),
        ):
            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE if visible else SW_HIDE)
        if on:
            place()  # again: tkinter doesn't move hidden windows
        else:
            show_menu(False)
            show_picker(False)

    def show_badges(ratings):
        """ratings: see render_badges(); empty hides them."""
        nonlocal badges_shown, badge_alone
        new = (ratings, arena_area(), deck_on_side(arena_settings())) if ratings else None
        if new == badges_shown:
            return
        badges_shown, badge_alone = new, None
        badge_canvas.delete("all")
        if not new:
            user32.ShowWindow(badges_hwnd, SW_HIDE)
            return
        # Right below the lists, wherever it was before.
        flags = NOSIZE | NOMOVE | SWP_NOACTIVATE | SWP_SHOWWINDOW
        user32.SetWindowPos(badges_hwnd, back_hwnd, 0, 0, 0, 0, flags)
        x, y, width, height = new[1]
        badges.geometry(f"{width}x{height}+{x}+{y}")  # after showing it: tkinter doesn't move hidden windows
        badge_font.configure(size=-max(10, height // 70))  # negative: pixels, so it grows with Arena's cards
        edge, half_y = badge_font.measure("00.0") // 4, badge_font.metrics("linespace") // 2
        for n, ((x, y), rating) in enumerate(zip(card_slots(width, height, len(ratings), new[2]), ratings)):
            if rating and rating.rate:
                text = rating_text(rating)
                half_x = badge_font.measure(text) // 2 + edge
                badge_canvas.create_rectangle(
                    x - half_x,
                    y - half_y,
                    x + half_x,
                    y + half_y,
                    fill=PANEL,
                    outline=GOLD if rating.best else DIM,
                    tags=f"card{n}",
                )
                badge_canvas.create_text(x, y, font=badge_font, fill=rating_color(rating), text=text, tags=f"card{n}")

    def uncover_zoom():
        """Leave only the label of the card under the mouse: Arena shows that card enlarged, over some of the others."""
        nonlocal badge_alone
        if not badges_shown:
            return
        ratings, (left, top, width, height), on_side = badges_shown
        x, y = bar.winfo_pointerxy()
        n = card_under(x - left, y - top, width, height, len(ratings), on_side)
        if n != badge_alone:
            badge_alone = n
            badge_canvas.itemconfigure("all", state="normal" if n is None else "hidden")
            badge_canvas.itemconfigure(f"card{n}", state="normal")

    def show_menu(on):
        nonlocal menu_open
        menu_open = on
        if on:
            x = on_screen(settings_button).right - menu.winfo_reqwidth()
            menu.geometry(f"+{max(box[0], x)}+{box[1] + top()}")
            menu.update_idletasks()
        show_on_top(menu_hwnd, on)

    def close_menu():
        """Close the settings or the picker when a mouse press starts outside of them. tkinter doesn't see clicks on
        Arena."""
        nonlocal mouse_down
        was_down, mouse_down = mouse_down, bool(user32.GetAsyncKeyState(1) & 0x8000)
        if mouse_down and not was_down:
            if menu_open and not mouse_on(menu) and not mouse_on(settings_button):
                show_menu(False)
            if picker_open and not mouse_on(picker) and not mouse_on(pair_spot):
                show_picker(False)

    def pair_pips():
        """Where the pair's mana symbols in the draft list are on the screen, which open the picker: RECT or None."""
        if shown and not folded and game and game.pack:
            line = next((label for (t, _), label in zip(upper.lines, upper.labels) if isinstance(t, Average)), None)
            area = line and line.bbox("pair")
            if area:
                canvas = on_screen(line)
                return wintypes.RECT(
                    canvas.left + area[0], canvas.top + area[1], canvas.left + area[2], canvas.top + area[3]
                )

    def place_pair_spot():
        """Keep pair_spot on the pair's mana symbols, as far as they are in sight."""
        nonlocal spot
        pips, rect, list_rect = pair_pips(), None, on_screen(upper.window)
        if pips:
            top, bottom = max(pips.top, list_rect.top), min(pips.bottom, list_rect.bottom)
            rect = (pips.left, top, pips.right - pips.left, bottom - top) if bottom > top else None
        if rect == spot:
            return
        if not rect:
            show_picker(False)
        show_on_top(spot_hwnd, rect)
        spot = rect
        if rect:
            pair_spot.geometry("{2}x{3}+{0}+{1}".format(*rect))  # after showing it: tkinter doesn't move hidden windows

    def draw_pips(canvas, left, middle, pair):
        """Mana symbols of a pair from left; empty circles without one. -> where they end"""
        size = control
        for color in pair or "  ":
            if color.strip():
                canvas.create_image(left, middle, anchor="w", image=pip(color, size, choice_pips))
                canvas.create_text(left + size / 2, middle, font=(UI_FONT[0], -size * 6 // 10), fill=INK, text=color)
            else:
                canvas.create_oval(left, middle - size // 2, left + size - 1, middle + size // 2, outline=DIM)
            left += size + 2
        return left - 2

    def draw_choices():
        size, height = control, control * 3 // 2
        auto.delete("all")
        text = auto.create_text(size // 2, height // 2, anchor="w", font=UI_FONT, fill=TEXT, text="Auto")
        width = draw_pips(auto, auto.bbox(text)[2] + size // 2, height // 2, game.guess_pair()) + size // 2
        auto.configure(width=width)
        if not game.chosen:
            auto.create_rectangle(1, 1, width - 2, height - 2, outline=GOLD)
        for choice, canvas in choices.items():
            canvas.delete("all")
            width = 3 * size
            if choice == game.chosen:
                canvas.create_rectangle(1, 1, width - 2, height - 2, outline=GOLD)
            draw_pips(canvas, width // 2 - size - 1, height // 2, choice)

    def show_picker(on):
        nonlocal picker_open
        picker_open = bool(on and spot)
        if picker_open:
            draw_choices()
            picker.update_idletasks()
            x = max(box[0], min(spot[0], box[0] + box[2] - picker.winfo_reqwidth()))  # inside the overlay if it fits
            picker.geometry(f"+{x}+{spot[1] + spot[3]}")
            picker.update_idletasks()
        show_on_top(picker_hwnd, picker_open)

    def choose(pair):
        """Rate this draft by the pair, or by the guessed one with None. The picker is only there in a draft."""
        game.chosen = pair
        set_lists(*render(game, detailed_on.get(), ignore_any_on.get()))
        show_picker(False)

    def on_screen(widget):
        """Its RECT. Not tk's winfo_rootx(), which misses moves of a hidden window."""
        rect = wintypes.RECT()
        user32.GetWindowRect(widget.winfo_id(), ctypes.byref(rect))
        return rect

    def mouse_on(widget):
        (x, y), rect = bar.winfo_pointerxy(), on_screen(widget)
        return rect.left <= x < rect.right and rect.top <= y < rect.bottom

    # The lists let all mouse events through to Arena, so take the wheel from Windows while the mouse is on one.
    MOUSE_LL, WM_MOUSEWHEEL = 14, 0x20A
    HookProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.argtypes = ctypes.c_int, HookProc, wintypes.HINSTANCE, wintypes.DWORD
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
    user32.CallNextHookEx.argtypes = wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    hook, wheel = None, 0

    @HookProc
    def on_mouse(code, message, info):
        """Only adds up the wheel: Windows holds the mouse until this returns, and tkinter can't be called here."""
        nonlocal wheel
        if code == 0 and message == WM_MOUSEWHEEL:
            wheel += ctypes.c_short.from_address(info + 10).value  # high word of MSLLHOOKSTRUCT.mouseData
            return 1  # keep it from Arena
        return user32.CallNextHookEx(None, code, message, info)

    def pane_under_mouse():
        if shown and not folded and not (menu_open and mouse_on(menu)):
            return next((p for p in panes if p.lines and mouse_on(p.window)), None)

    def take_wheel():
        nonlocal hook, wheel
        pane = pane_under_mouse()
        if pane and not hook:
            hook = user32.SetWindowsHookExW(MOUSE_LL, on_mouse, None, 0)
        elif hook and not pane:
            user32.UnhookWindowsHookEx(hook)
            hook = None
        delta, wheel = wheel, 0
        if pane and delta:
            pane.scroll(-delta // 2)

    def hovered():
        """(card, label) under the mouse."""
        pane = pane_under_mouse()
        if pane:
            for (_, card), label in zip(pane.lines, pane.labels):
                if card and mouse_on(label):
                    return card, label
        return None, None

    def hover():
        card, label = hovered()
        path = card and images.path(card)
        if path and card.grp not in pictures:
            try:
                image = Image.open(path)
                height = min(image.height, bar.winfo_screenheight() // 2)
                pictures[card.grp] = ImageTk.PhotoImage(
                    image.resize((image.width * height // image.height, height), Image.LANCZOS)
                )
            except OSError:  # damaged file: fetch it again
                os.remove(path)
                path = None
        if path:
            image = pictures[card.grp]
            picture.configure(image=image)
            list_rect = on_screen(upper.window)
            x = list_rect.right + 8
            if x + image.width() > bar.winfo_screenwidth():
                x = list_rect.left - image.width() - 8
            y = min(on_screen(label).top, bar.winfo_screenheight() - image.height())
            preview.geometry(f"+{x}+{y}")
            preview.update_idletasks()
        show_on_top(preview_hwnd, path)

    quitting = threading.Event()  # set by the tray icon's thread, which can't call tkinter

    def hover_tick():
        if quitting.is_set():
            bar.quit()
            return
        try:
            close_menu()
            take_wheel()
            hover()
            uncover_zoom()
            place_pair_spot()
        except Exception:
            log_error()
        # Often enough to scroll smoothly and not miss a click.
        bar.after(20 if hook or menu_open or picker_open else 100 if shown else 500, hover_tick)

    def fold():
        """Toggle between the full overlay and just the title bar."""
        nonlocal folded
        folded = not folded
        show(shown)

    def attach():
        """Toggle between attached to Arena's left side and detached."""
        nonlocal attached, box
        attached = not attached
        if attached:
            box = dock(*arena_area())
        place()

    def follow():
        """Keep an attached overlay on Arena's window when that moves."""
        nonlocal box
        if attached and box != dock(*arena_area()):
            box = dock(*arena_area())
            place()

    def close_news():
        news.clear()
        news_button.pack_forget()
        handle.configure(text=name())
        mark_seen()

    def restart():
        """Install the update. The overlay reads Arena's log from the start again, so it picks up a running game."""
        try:
            updater.install()
        except OSError:
            updater.failed = True
            log_error()
        else:
            sys.exit()

    def show_update():
        text = updater.button()
        if text and not update_button.winfo_manager():
            update_button.grid(row=5, column=0, columnspan=3, sticky="ew", padx=control, pady=control // 2)
            update_dot.place(in_=settings_button, relx=1, rely=0, x=-3, y=3, anchor="ne")
        if text:
            update_button.configure(text=text)

    def update():
        nonlocal game, tail
        if updater.setup:
            restart()
        show_update()
        if demo:
            if not shown:
                show(True)
            set_lists(*demo)
            return 1000
        arena = user32.FindWindowW("UnityWndClass", "MTGA")
        if not arena:
            game = None
            show_badges([])
            if shown:
                show(False)
            return 2000
        active = user32.GetForegroundWindow() in (arena, *hwnds)
        if shown != active:
            show(active)
        if active:  # a minimized Arena has no place to follow to
            follow()
        if news:
            show_badges([])
            set_lists([(n, None) for n in news], [])
            return 300
        if not game:
            try:
                game, tail = Game(CardDB(LOG)), Tail(LOG)
            except (OSError, sqlite3.Error):
                set_lists([("Waiting for Arena to finish loading or updating...", None)], [])
                return 1000
        for line in tail.lines():
            for _ in game.feed(line):
                pass
        set_lists(*render(game, detailed_on.get(), ignore_any_on.get()))
        show_badges(render_badges(game) if active and on_cards_on.get() else [])
        return 300

    def tick():
        delay = 2000
        try:
            delay = update()
        except Exception:  # one odd log line must not freeze the overlay
            log_error()
        bar.after(delay, tick)

    show(False)
    show_badges([])
    hover_tick()
    bar.after(50, tick)
    tray = start_tray(NAME, quitting.set)
    try:
        bar.mainloop()
    finally:
        tray.stop()
