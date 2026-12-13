"""The overlay window: follows Arena's log and draws on top of the game."""
import json
import os
import sqlite3
import sys

from sidekick import VERSION, downloads
from sidekick.cards import CardDB
from sidekick.changelog import mark_seen, whats_new
from sidekick.downloads import Images, Updater, log_error
from sidekick.game import Game
from sidekick.render import render

LOG = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Wizards Of The Coast\MTGA\Player.log")
EDGE, CORNER = 6, 16  # pixels: how thick the edges are, and how far a corner reaches along them
MIN_WIDTH, MIN_HEIGHT = 200, 100
MIN_FONT, MAX_FONT = 6, 30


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
    """-> (width, height, font size) as the user left them"""
    try:
        with open(os.path.join(downloads.DATA, "window.json"), encoding="utf-8") as f:
            width, height, font = map(int, json.load(f))
    except (OSError, ValueError, TypeError):
        return 540, 500, 10
    return max(MIN_WIDTH, width), max(MIN_HEIGHT, height), max(MIN_FONT, min(font, MAX_FONT))


def save_layout(width, height, font):
    os.makedirs(downloads.DATA, exist_ok=True)
    with open(os.path.join(downloads.DATA, "window.json"), "w", encoding="utf-8") as f:
        json.dump([width, height, font], f)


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
    return (x + width - new_width if side[0] < 0 else x, y + height - new_height if side[1] < 0 else y,
            new_width, new_height)


def run_overlay(demo=None):
    """demo: lines to show all the time instead of following Arena, next to an overlay that already runs."""
    import ctypes
    import tkinter as tk
    from ctypes import wintypes
    from tkinter.font import Font
    from PIL import Image, ImageTk
    from sidekick.rows import PANEL, TEXT, draw_row
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    ERROR_ALREADY_EXISTS = 183
    kernel32.CreateMutexW(None, False, "MTGA Sidekick")  # held until this process ends
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS and not demo:
        return
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    news = whats_new()  # first, because the updater may create DATA
    game, tail, shown, folded, updater = None, None, False, False, Updater()

    bar = tk.Tk()  # title and edges around a hole
    body = tk.Toplevel(bar)  # the text, in that hole; lets clicks through to Arena
    preview = tk.Toplevel(bar)  # card image next to the line under the mouse
    for w in (bar, body, preview):
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 1 if w is preview else 0.97)
    EDGE_COLOR = "#2E384C"
    HOLE = "#010203"  # Windows doesn't draw this color and lets clicks on it through
    bar.configure(bg=EDGE_COLOR)
    bar.attributes("-transparentcolor", HOLE)
    title = tk.Frame(bar, bg=EDGE_COLOR)
    title.pack(fill="x")
    tk.Frame(bar, bg=HOLE).pack(fill="both", expand=True, padx=EDGE, pady=(0, EDGE))
    width, height, size = load_layout()
    box = (20, 120, width, height)
    font, small, pips = Font(bar, family="Bahnschrift"), Font(bar, family="Bahnschrift"), {}
    tools = tk.Frame(title, bg=EDGE_COLOR)  # only there while the mouse is on the title
    slider = tk.Scale(tools, from_=MIN_FONT, to=MAX_FONT, orient="horizontal", showvalue=False, length=90, width=10,
                      bg="#888", troughcolor="#222", bd=0, highlightthickness=0, cursor="hand2")
    slider.set(size)
    slider.pack(side="right", padx=(0, CORNER))
    tk.Label(tools, text="Text size", bg=EDGE_COLOR, fg="white", font=("Segoe UI", 9)).pack(side="right")
    NAME = f"MTGA Sidekick {VERSION or '(local build)'}"
    handle = tk.Label(title, text=NAME, bg=EDGE_COLOR, fg="white", font=("Segoe UI", 9), padx=8, anchor="w")
    handle.pack(side="left", fill="both", expand=True)
    notice = tk.Label(title, text="Update ready - click to restart", bg="#1b5e20", fg="white",
                      font=("Segoe UI", 9, "bold"), padx=8, cursor="hand2")  # packed once there is an update
    news_button = tk.Label(title, text="What's new - click to close", bg="#0D47A1", fg="white",
                           font=("Segoe UI", 9, "bold"), padx=8, cursor="hand2")
    if news:
        news_button.pack(side="right", fill="y")
    body.configure(bg=PANEL)
    content, scrolled = tk.Frame(body, bg=PANEL), 0
    picture = tk.Label(preview, bd=0)
    picture.pack()
    lines, labels, images, pictures = [], [], Images(), {}

    def wrap():
        return box[2] - 2 * EDGE - 16

    def set_lines(new):
        if new == lines:
            return
        lines[:] = new
        for label in labels:
            label.destroy()
        labels[:] = [
            tk.Label(content, text=t, bg=PANEL, fg=TEXT, justify="left", anchor="w", bd=0, pady=0, font=font,
                     wraplength=wrap()) if isinstance(t, str) else
            tk.Canvas(content, bg=PANEL, height=1, width=1, highlightthickness=0) for t, _ in new]
        for label in labels:
            label.pack(fill="x")
            label.bind("<Configure>", lambda e: draw(e.widget))

    def draw(widget):
        if isinstance(widget, tk.Canvas):
            draw_row(widget, *lines[labels.index(widget)], font, small, pips)

    def set_size(value):
        font.configure(size=int(value))  # the labels follow their font
        small.configure(size=round(int(value) * 0.7))
        pips.clear()
        for label in labels:
            draw(label)

    def scroll(pixels=0):
        nonlocal scrolled
        scrolled = max(0, min(scrolled + pixels, content.winfo_reqheight() + 12 - body.winfo_height()))
        content.place(x=8, y=6 - scrolled, relwidth=1, width=-16)

    def place():
        x, y, width, height = box
        top = title.winfo_reqheight()
        bar.geometry(f"{width}x{top if folded else height}+{x}+{y}")
        body.geometry(f"{width - 2 * EDGE}x{height - top - EDGE}+{x + EDGE}+{y + top}")
        for label in labels:
            if isinstance(label, tk.Label):  # the others redraw themselves
                label.configure(wraplength=wrap())

    def side(e):
        if folded or e.widget in (slider, notice, news_button):
            return 0, 0
        return grabbed(e.x_root - box[0], e.y_root - box[1], *box[2:])

    def press(e):
        grab.clear()
        if e.widget not in (slider, notice, news_button):
            grab.update(x=e.x_root, y=e.y_root, box=box, side=side(e))

    def motion(e):
        nonlocal box
        if grab:
            box = drag(grab["box"], grab["side"], e.x_root - grab["x"], e.y_root - grab["y"])
            place()

    def release(e):
        try:
            save_layout(*box[2:], slider.get())
        except OSError:
            log_error()

    grab = {}
    CURSORS = {(0, 0): "", (-1, 0): "size_we", (1, 0): "size_we", (0, -1): "size_ns", (0, 1): "size_ns",
               (-1, -1): "size_nw_se", (1, 1): "size_nw_se", (1, -1): "size_ne_sw", (-1, 1): "size_ne_sw"}
    bar.bind("<Motion>", lambda e: bar.configure(cursor=CURSORS[side(e)]))
    bar.bind("<Button-1>", press)  # bar's bindings also get the events of everything in it
    bar.bind("<B1-Motion>", motion)
    bar.bind("<ButtonRelease-1>", release)
    bar.bind("<MouseWheel>", lambda e: scroll(-e.delta // 2))
    set_size(size)
    slider.configure(command=set_size)
    for w in (body, content):
        w.bind("<Configure>", lambda e: scroll())
    handle.bind("<Button-3>", lambda e: fold())
    notice.bind("<Button-1>", lambda e: restart())
    news_button.bind("<Button-1>", lambda e: close_news())
    bar.update_idletasks()
    place()

    bar.update()
    EXSTYLE, LAYERED, TRANSPARENT, NOACTIVATE = -20, 0x80000, 0x20, 0x8000000
    SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
    bar_hwnd, body_hwnd, preview_hwnd = (user32.GetParent(w.winfo_id()) for w in (bar, body, preview))
    through = NOACTIVATE | LAYERED | TRANSPARENT
    for hwnd, flags in ((bar_hwnd, NOACTIVATE), (body_hwnd, through), (preview_hwnd, through)):
        user32.SetWindowLongW(hwnd, EXSTYLE, user32.GetWindowLongW(hwnd, EXSTYLE) | flags)

    def show(on):
        nonlocal shown
        shown = on
        # Not tk's deiconify(): it takes keyboard focus away from Arena.
        for hwnd, visible in ((bar_hwnd, on), (body_hwnd, on and not folded)):
            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE if visible else SW_HIDE)

    # The list lets all mouse events through to Arena, so take the wheel from Windows while the mouse is on the list.
    MOUSE_LL, WM_MOUSEWHEEL = 14, 0x20A
    HookProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.argtypes = ctypes.c_int, HookProc, wintypes.HINSTANCE, wintypes.DWORD
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.UnhookWindowsHookEx.argtypes = wintypes.HHOOK,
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

    def on_list():
        x, y = bar.winfo_pointerxy()
        return (shown and not folded and 0 <= x - body.winfo_rootx() < body.winfo_width()
                and 0 <= y - body.winfo_rooty() < body.winfo_height())

    def take_wheel():
        nonlocal hook, wheel
        if on_list() and not hook:
            hook = user32.SetWindowsHookExW(MOUSE_LL, on_mouse, None, 0)
        elif hook and not on_list():
            user32.UnhookWindowsHookEx(hook)
            hook = None
        if wheel:
            delta, wheel = wheel, 0
            scroll(-delta // 2)

    def hovered():
        """(card, label) under the mouse."""
        y = bar.winfo_pointery()
        if on_list():
            for (_, card), label in zip(lines, labels):
                if card and 0 <= y - label.winfo_rooty() < label.winfo_height():
                    return card, label
        return None, None

    def hover():
        card, label = hovered()
        path = card and images.path(card.grp)
        if path and card.grp not in pictures:
            try:
                image = Image.open(path)
                height = min(image.height, bar.winfo_screenheight() // 2)
                pictures[card.grp] = ImageTk.PhotoImage(
                    image.resize((image.width * height // image.height, height), Image.LANCZOS))
            except OSError:  # damaged file: fetch it again
                os.remove(path)
                path = None
        if path:
            image = pictures[card.grp]
            picture.configure(image=image)
            x = body.winfo_rootx() + body.winfo_width() + 8
            if x + image.width() > bar.winfo_screenwidth():
                x = body.winfo_rootx() - image.width() - 8
            y = min(label.winfo_rooty(), bar.winfo_screenheight() - image.height())
            preview.geometry(f"+{x}+{y}")
            preview.update_idletasks()
        user32.ShowWindow(preview_hwnd, SW_SHOWNOACTIVATE if path else SW_HIDE)

    def show_tools():
        if user32.GetAsyncKeyState(1) & 0x8000:  # mouse button held: the slider may be in use
            return
        x, y = bar.winfo_pointerxy()
        on = (shown and 0 <= x - title.winfo_rootx() < title.winfo_width()
              and 0 <= y - title.winfo_rooty() < title.winfo_height())
        if on and not tools.winfo_manager():
            handle.configure(text=NAME + " - wheel scrolls, right-click folds")
            tools.pack(side="right", before=handle)
        elif not on and tools.winfo_manager():
            handle.configure(text=NAME)
            tools.pack_forget()

    def hover_tick():
        try:
            show_tools()
            take_wheel()
            hover()
        except Exception:
            log_error()
        bar.after(20 if hook else 100, hover_tick)  # often enough to scroll smoothly

    def fold():
        """Toggle between the full overlay and just the title bar."""
        nonlocal folded
        folded = not folded
        place()
        show(shown)

    def close_news():
        news.clear()
        news_button.pack_forget()
        mark_seen()

    def restart():
        """Install the update. The overlay reads Arena's log from the start again, so it picks up a running game."""
        notice.pack_forget()
        try:
            updater.install()
        except OSError:
            log_error()
        else:
            sys.exit()

    def update():
        nonlocal game, tail
        if demo:
            if not shown:
                show(True)
            set_lines(demo)
            return 1000
        arena = user32.FindWindowW("UnityWndClass", "MTGA")
        if not arena:
            game = None
            if shown:
                show(False)
            if updater.setup:  # during a game only when asked to
                restart()
            return 2000
        if updater.setup and not notice.winfo_manager():
            notice.pack(side="right", fill="y")
        active = user32.GetForegroundWindow() in (arena, bar_hwnd, body_hwnd)
        if shown != active:
            show(active)
        if news:
            set_lines([(line, None) for line in news])
            return 300
        if not game:
            try:
                game, tail = Game(CardDB(LOG)), Tail(LOG)
            except (OSError, sqlite3.Error):
                set_lines([("Waiting for Arena to finish loading or updating...", None)])
                return 1000
        for line in tail.lines():
            for _ in game.feed(line):
                pass
        set_lines(render(game))
        return 300

    def tick():
        delay = 2000
        try:
            delay = update()
        except Exception:  # one odd log line must not freeze the overlay
            log_error()
        bar.after(delay, tick)

    show(False)
    hover_tick()
    bar.after(50, tick)
    bar.mainloop()
