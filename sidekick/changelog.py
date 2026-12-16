"""What's new after an update, from the CHANGELOG.md that towncrier writes for every release."""

import os
import re
from typing import NamedTuple

from sidekick import VERSION, downloads
from sidekick.downloads import log_error, newer

CHANGELOG = os.path.join(os.path.dirname(os.path.dirname(__file__)), "CHANGELOG.md")
BEFORE_NEWS = "0.0.3"  # the last version that didn't remember what the user has seen


class News(NamedTuple):
    kind: str  # "version", "section" or "change"
    text: str
    note: str = ""  # a version's date, or what a change says after its first sentence
    section: str = ""  # that a change is in


def changes(text, since):
    """News about all versions after since, without internal changes."""
    news, wanted, section = [], False, ""
    for line in text.splitlines():
        if line.startswith("## "):
            _, version, date = line.split()
            wanted, section = newer(version, since), ""
            if wanted:
                news.append(News("version", version, date.strip("()")))
        elif line.startswith("### "):
            section = line[4:] if wanted and line != "### Internal" else ""
            if section:
                news.append(News("section", section))
        elif section and line.startswith("- "):
            line = re.sub(r" \(#\d+(, #\d+)*\)$", "", line[2:])  # issue numbers mean nothing to users
            first, *rest = re.split(r"(?<=\.) ", line, maxsplit=1)
            news.append(News("change", first, "".join(rest), section))
    return news if any(n.kind == "change" for n in news) else []


def seen_path():
    return os.path.join(downloads.DATA, "seen.txt")


def whats_new():
    """-> News to show, empty if the user knows this version. Call before anything else creates DATA."""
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
