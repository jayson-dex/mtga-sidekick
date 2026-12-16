import pytest

from sidekick import changelog, downloads
from sidekick.changelog import News, changes, mark_seen, whats_new

TEXT = """# Changelog

<!-- towncrier release notes start -->

## 0.0.10 (2026-12-20)

### New

- Shows more. Scroll to see it. Or don't. (#4, #12)

### Internal

- Moved code. (#5)


## 0.0.9 (2026-12-15)

### Fixed

- Crashes less. (#3)


## 0.0.3 (2026-12-01)

### New

- Old news. (#1)
"""
LATEST = [
    News("version", "0.0.10", "2026-12-20"),
    News("section", "New"),
    News("change", "Shows more.", "Scroll to see it. Or don't.", "New"),
]
SKIPPED = [
    News("version", "0.0.9", "2026-12-15"),
    News("section", "Fixed"),
    News("change", "Crashes less.", "", "Fixed"),
]


def test_changes():
    assert changes(TEXT, "0.0.9") == LATEST
    assert changes(TEXT, "0.0.3") == LATEST + SKIPPED
    assert changes(TEXT, "0.0.10") == []


def test_only_internal_changes_are_no_news():
    assert changes("## 0.0.5 (2026-12-20)\n\n### Internal\n\n- Moved code. (#5)\n", "0.0.4") == []


@pytest.fixture
def data(tmp_path, monkeypatch):
    """Version 0.0.10 is running. -> the DATA folder, which doesn't exist yet"""
    (tmp_path / "CHANGELOG.md").write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(changelog, "CHANGELOG", str(tmp_path / "CHANGELOG.md"))
    monkeypatch.setattr(changelog, "VERSION", "0.0.10")
    monkeypatch.setattr(downloads, "DATA", str(tmp_path / "data"))
    return tmp_path / "data"


def test_fresh_install_has_no_news(data):
    assert whats_new() == []
    assert (data / "seen.txt").read_text() == "0.0.10"
    assert whats_new() == []


def test_news_until_seen(data):
    data.mkdir()  # left by a version that didn't write seen.txt
    assert whats_new() == whats_new() == LATEST + SKIPPED
    mark_seen()
    assert whats_new() == []


def test_news_since_the_version_seen_last(data):
    data.mkdir()
    (data / "seen.txt").write_text("0.0.9")
    assert whats_new() == LATEST


def test_damaged_file_is_logged(data):
    data.mkdir()
    (data / "seen.txt").write_text("?")
    assert whats_new() == []
    assert (data / "error.log").exists()


def test_local_build_has_no_news(data, monkeypatch):
    monkeypatch.setattr(changelog, "VERSION", "")
    data.mkdir()
    assert whats_new() == []
