"""The overlay window: follows Arena's log and draws on top of the game."""
import os
import sqlite3
import sys

from sidekick import VERSION
from sidekick.cards import CardDB
from sidekick.downloads import Images, Updater, log_error
from sidekick.game import Game
from sidekick.render import render

LOG = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Wizards Of The Coast\MTGA\Player.log")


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


def run_overlay():
    import ctypes
    import tkinter as tk
    from PIL import Image, ImageTk
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    ERROR_ALREADY_EXISTS = 183
    kernel32.CreateMutexW(None, False, "MTGA Sidekick")  # held until this process ends
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        return
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    game, tail, shown, folded, updater = None, None, False, False, Updater()

    bar = tk.Tk()  # drag handle; the text window below it lets clicks through to Arena
    body = tk.Toplevel(bar)
    preview = tk.Toplevel(bar)  # card image next to the line under the mouse
    for w in (bar, body, preview):
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 1 if w is preview else 0.85)
    handle = tk.Label(bar, text=f"MTGA Sidekick {VERSION or '(local build)'} - drag me, right-click to fold",
                      bg="#444", fg="white", font=("Segoe UI", 9), padx=8)
    handle.pack(side="left", fill="both", expand=True)
    notice = tk.Label(bar, text="Update ready - click to restart", bg="#1b5e20", fg="white",
                      font=("Segoe UI", 9, "bold"), padx=8, cursor="hand2")  # packed once there is an update
    body.configure(bg="#111", padx=8, pady=6)
    picture = tk.Label(preview, bd=0)
    picture.pack()
    lines, labels, images, pictures = [], [], Images(), {}

    def set_lines(new):
        if new == lines:
            return
        lines[:] = new
        for label in labels:
            label.destroy()
        labels[:] = [tk.Label(body, text=t, bg="#111", fg="#eee", justify="left", anchor="w", bd=0, pady=0,
                              font=("Consolas", 10), wraplength=520) for t, _ in new]
        for label in labels:
            label.pack(fill="x")

    def place(x, y):
        bar.geometry(f"+{x}+{y}")
        body.geometry(f"+{x}+{y + handle.winfo_reqheight()}")

    grab = {}
    handle.bind("<Button-1>", lambda e: grab.update(x=e.x, y=e.y))
    handle.bind("<B1-Motion>", lambda e: place(e.x_root - grab["x"], e.y_root - grab["y"]))
    handle.bind("<Button-3>", lambda e: fold())
    notice.bind("<Button-1>", lambda e: restart())
    place(20, 120)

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

    def hovered():
        """(card, label) under the mouse. Polled, because the list lets mouse events through to Arena."""
        x, y = bar.winfo_pointerxy()
        if shown and not folded and 0 <= x - body.winfo_rootx() < body.winfo_width():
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

    def hover_tick():
        try:
            hover()
        except Exception:
            log_error()
        bar.after(100, hover_tick)

    def fold():
        """Toggle between the full overlay and just the title bar."""
        nonlocal folded
        folded = not folded
        show(shown)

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
