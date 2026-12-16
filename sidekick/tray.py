"""The icon next to Windows' clock, with a menu to quit or not start with Windows."""

import winreg

import pystray
from PIL import Image, ImageDraw

from sidekick.downloads import log_error
from sidekick.rows import GOLD, INK

NAME = "MTGA Sidekick"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"  # written by the installer
# Where Task Manager turns entries of RUN off. Not deleting the entry itself: each update writes it again.
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def read(path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, NAME)[0]
    except OSError:
        return None


def installed():
    return read(RUN) is not None


def autostart():
    state = read(APPROVED)
    return not (state and state[0] & 1)  # odd: turned off


def set_autostart(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, APPROVED) as key:
        winreg.SetValueEx(key, NAME, 0, winreg.REG_BINARY, bytes([2 if on else 3]) + bytes(11))


def toggle_autostart():
    try:
        set_autostart(not autostart())
    except OSError:
        log_error()


def draw_icon():
    """Two cards, one behind the other. build.bat also makes the program's icon from this."""
    image = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((16, 8, 168, 208), 28, fill="#8C6F2E", outline=INK, width=12)
    draw.rounded_rectangle((80, 40, 240, 248), 28, fill=GOLD, outline=INK, width=12)
    return image


def start_tray(title, on_quit):
    """Shows the icon until its stop() is called; the process can't end before that. on_quit runs in another thread."""
    menu = pystray.Menu(
        pystray.MenuItem(
            "Start with Windows", lambda: toggle_autostart(), checked=lambda item: autostart(), visible=installed()
        ),
        pystray.MenuItem("Quit", lambda: on_quit()),
    )
    icon = pystray.Icon(NAME, draw_icon(), title, menu)
    icon.run_detached()
    return icon
