"""What's new after an update, from the CHANGELOG.md that towncrier writes for every release."""

import os

from sidekick import VERSION, downloads
from sidekick.downloads import log_error, newer

CHANGELOG = os.path.join(os.path.dirname(os.path.dirname(__file__)), "CHANGELOG.md")
BEFORE_NEWS = "0.0.3"  # the last version that didn't remember what the user has seen


def changes(text, since):
    """The lines about all versions after since, without internal changes."""
    lines, wanted, keep = [], False, False
    for line in text.splitlines():
        if line.startswith("## "):
            wanted = keep = newer(line.split()[1], since)
        elif line.startswith("### "):
            keep = wanted and line != "### Internal"
        if keep and line.strip():
            lines.append(line.lstrip("# "))
    return lines if any(line.startswith("- ") for line in lines) else []


def seen_path():
    return os.path.join(downloads.DATA, "seen.txt")


def whats_new():
    """-> lines to show, empty if the user knows this version. Call before anything else creates DATA."""
    if not VERSION:
        return []
    if not os.path.isdir(downloads.DATA):  # just installed
        mark_seen()
        return []
    try:
        since = BEFORE_NEWS
        if os.path.exists(seen_path()):
            with open(seen_path(), encoding="utf-8") as f:
                since = f.read()
        with open(CHANGELOG, encoding="utf-8") as f:
            return changes(f.read(), since)
    except (OSError, ValueError):
        log_error()
        return []


def mark_seen():
    try:
        os.makedirs(downloads.DATA, exist_ok=True)
        with open(seen_path(), "w", encoding="utf-8") as f:
            f.write(VERSION)
    except OSError:
        log_error()
