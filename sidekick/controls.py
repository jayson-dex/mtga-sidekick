"""Slider and switch of the settings. tkinter's own look like Windows 95."""

import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from sidekick.rows import GOLD, PANEL, TEXT

GROOVE = "#3A465E"  # the part of a slider or switch that isn't filled


def value_at(x, width, height, low, high):
    """The slider's value with the middle of its knob at x. The knob is as wide as the slider is high."""
    share = (x - height / 2) / (width - height)
    return round(low + (high - low) * max(0, min(share, 1)))


def draw_track(width, height, knob, thick, left, right):
    """A round knob, its left side at knob, on a track this thick: in color left before the knob and right after it."""
    n = 4  # drawn large and scaled down, like pip()
    image = Image.new("RGB", (n * width, n * height), PANEL)
    draw = ImageDraw.Draw(image)
    top, middle = (height - thick) / 2, knob + height / 2
    inset = (height - thick) / 2  # a thin track ends below the middle of the knob, not beside it
    for start, end, color in ((inset, width - inset, right), (inset, middle + thick / 2, left)):
        box = n * start, n * top, n * end - 1, n * (top + thick) - 1
        draw.rounded_rectangle(box, n * thick / 2, fill=color)
    gap = height / 8 if thick == height else 0  # inside a switch
    box = n * (knob + gap), n * gap, n * (knob + height - gap) - 1, n * (height - gap) - 1
    draw.ellipse(box, fill=TEXT)
    return ImageTk.PhotoImage(image.resize((width, height), Image.LANCZOS))


class Slider(tk.Label):
    def __init__(self, parent, low, high, value, height, command):
        """command: called with the new value when the user changes it."""
        super().__init__(parent, bg=PANEL, bd=0, cursor="hand2")
        self.low, self.high, self.value, self.height, self.command = low, high, value, height, command
        self.width = 9 * height
        self.bind("<Button-1>", self.move)
        self.bind("<B1-Motion>", self.move)
        self.draw()

    def get(self):
        return self.value

    def move(self, e):
        value = value_at(e.x, self.width, self.height, self.low, self.high)
        if value != self.value:
            self.value = value
            self.draw()
            self.command(value)

    def draw(self):
        knob = (self.width - self.height) * (self.value - self.low) / (self.high - self.low)
        self.image = draw_track(self.width, self.height, knob, max(2, self.height // 4), GOLD, GROOVE)
        self.configure(image=self.image)


class Switch(tk.Label):
    def __init__(self, parent, on, height):
        super().__init__(parent, bg=PANEL, bd=0, cursor="hand2")
        width = 2 * height
        self.images = [
            draw_track(width, height, 0, height, GROOVE, GROOVE),
            draw_track(width, height, width - height, height, GOLD, GOLD),
        ]
        self.on = on
        self.configure(image=self.images[on])
        self.bind("<Button-1>", self.toggle)

    def get(self):
        return self.on

    def toggle(self, e=None):
        self.on = not self.on
        self.configure(image=self.images[self.on])
