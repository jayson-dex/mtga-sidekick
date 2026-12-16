"""One of the overlay's scrollable lists, in a window of its own."""

import tkinter as tk

from sidekick.rows import PANEL, TEXT, draw_row


class Pane:
    def __init__(self, parent, font, small, pips):
        """font, small and pips: see draw_row()."""
        self.font, self.small, self.pips = font, small, pips
        self.lines, self.labels, self.scrolled, self.wrap = [], [], 0, 1
        self.window = tk.Toplevel(parent, bg=PANEL)
        self.window.attributes("-transparentcolor", PANEL)  # the overlay has a background of its own behind this
        self.content = tk.Frame(self.window, bg=PANEL)
        for w in (self.window, self.content):
            w.bind("<Configure>", lambda e: self.scroll())

    def set_lines(self, new):
        """new: [(text, Rating, Row or News, card or None)]"""
        if new == self.lines:
            return
        self.lines = list(new)
        for label in self.labels:
            label.destroy()
        self.labels = [
            tk.Label(
                self.content,
                text=t,
                bg=PANEL,
                fg=TEXT,
                justify="left",
                anchor="w",
                bd=0,
                pady=0,
                font=self.font,
                wraplength=self.wrap,
            )
            if isinstance(t, str)
            else tk.Canvas(self.content, bg=PANEL, height=1, width=1, highlightthickness=0)
            for t, _ in new
        ]
        for label in self.labels:
            label.pack(fill="x")
            label.bind("<Configure>", lambda e: self.draw(e.widget))

    def draw(self, label):
        if isinstance(label, tk.Canvas):
            draw_row(label, *self.lines[self.labels.index(label)], self.font, self.small, self.pips)

    def redraw(self):
        for label in self.labels:
            self.draw(label)

    def scroll(self, pixels=0):
        hidden = self.content.winfo_reqheight() + 12 - self.window.winfo_height()
        self.scrolled = max(0, min(self.scrolled + pixels, hidden))
        self.content.place(x=8, y=6 - self.scrolled, relwidth=1, width=-16)

    def place(self, x, y, width, height):
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.wrap = width - 16
        for label in self.labels:
            if isinstance(label, tk.Label):  # the others redraw themselves
                label.configure(wraplength=self.wrap)
