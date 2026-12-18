import gzip
import io
import json
import os
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from sidekick import downloads
from sidekick.downloads import (
    Bonus,
    Cube,
    Images,
    Stats,
    Updater,
    bonus_cards,
    find_cube,
    load_cubes,
    newer,
    win_rates,
)


def test_win_rates(monkeypatch):
    # A: 2 copies in a win, 1 in a loss -> 66.7%; B is below the sample limit.
    monkeypatch.setattr(downloads, "MIN_SAMPLE", 3)
    dump = (
        "main_colors,splash_colors,won,opening_hand_A,drawn_A,opening_hand_B,drawn_B\n"
        "WU,,True,1,1,0,1\nWU,,False,0,1,0,0\nBR,,False,0,1,0,0\nWUB,,True,0,4,0,0\n"
        "WU,,True,0,0,0,0\n" + "WU,G,False,0,0,0,0\n" * 3 + "UB,R,True,0,0,0,0\n"  # games without A or B
    )
    assert win_rates(io.BytesIO(gzip.compress(dump.encode()))) == {
        "rates": {"A": 75},  # 6 of 8, with the three-color deck
        "pairs": {"WU": {"A": pytest.approx(66.67, abs=0.01)}, "BR": {}},
        "averages": {"all": pytest.approx(77.78, abs=0.01), "WU": 75, "BR": 0},
        "decks": {"WU": pytest.approx(66.67, abs=0.01), "WU+": 0},  # BR, UB+: too few games; WUB: three colors
    }


def test_find_cube():
    cubes = {"Cube": list("ABCDEFGH"), "Cube - Powered": list("ABCDEFGHIJ")}
    assert find_cube(set("ABCIJ"), cubes) == "Cube - Powered"
    assert find_cube(set("ABCDX"), cubes) == "Cube"  # one card is new
    assert find_cube(set("ABXYZ"), cubes) is None
    assert find_cube(set("AB"), {}) is None


@pytest.fixture
def lands(tmp_path, monkeypatch):
    """17Lands with data for one cube. -> list of the fetched addresses; fails after clear()ing online"""
    monkeypatch.setattr(downloads, "DATA", str(tmp_path / "data"))
    monkeypatch.setattr(downloads, "MIN_SAMPLE", 1)
    monkeypatch.setattr(downloads.threading, "Thread", lambda target, daemon: SimpleNamespace(start=target))
    table = (
        'main_colors,splash_colors,won,deck_A,opening_hand_A,drawn_A,"deck_B, C","opening_hand_B, C","drawn_B, C"\n'
        "WU,,True,1,1,0,1,0,0\n"
    )
    server = SimpleNamespace(fetched=[], headers={}, online=True)

    def urlopen(request, timeout):
        url = request.full_url
        server.fetched.append(url)
        server.headers = request.headers
        if not server.online:
            raise OSError
        if url == downloads.SETS:
            return io.BytesIO(json.dumps({"expansions": ["TDM", "Y25TDM", "Cube - Old", "Cube - New"]}).encode())
        if "Cube_-_New.PremierDraft." not in url:
            raise urllib.error.HTTPError(url, 404, "", {}, None)
        reply = io.BytesIO(gzip.compress(table.encode()))
        reply.headers = {"Last-Modified": "Sun, 22 Nov 2026 18:52:04 GMT"}
        return reply

    monkeypatch.setattr(downloads.urllib.request, "urlopen", urlopen)
    return server


def test_cube(lands):
    cube = Cube({"A", "B, C"})
    assert cube.set_code == "Cube - New" and cube.cards == ["A", "B, C"]
    assert cube.rates == {"A": 100} and cube.note == ""
    assert cube.rates_in("WU") == ({"A": 100}, 100)
    assert cube.decks == {"WU": 100}
    assert cube.fits({"A"}) and not cube.fits({"X"})
    assert not any("TDM" in url for url in lands.fetched)
    other = Cube({"X", "Y"})
    assert other.cards == [] and "No card list" in other.status and not other.fits({"X"})


def test_rates_in_a_color_pair(lands):
    stats = Stats("Cube - New")
    stats.use(
        {"rates": {"A": 60, "B": 50}, "pairs": {"BG": {"A": 70}, "UR": {}}, "averages": {"all": 55, "BG": 58, "UR": 1}}
    )
    assert stats.rates_in("BG") == ({"A": 70, "B": 53}, 58)  # B: too few games, 5 below the average as in all decks
    assert stats.rates_in("UR") is None  # too few games for every card, so the average says little
    assert stats.rates_in("WU") is None


def test_rates_cached_by_older_versions_are_replaced(lands):
    path = Path(downloads.DATA) / "Cube - New.json"
    path.parent.mkdir()
    path.write_text('{"A": 12}')
    lands.online = False
    stats = Stats("Cube - New")
    assert stats.rates == {"A": 12} and stats.rates_in("WU") is None and stats.note == ""  # better than none
    lands.online = True
    assert Stats("Cube - New").rates == {"A": 100}
    assert "If-modified-since" not in lands.headers  # otherwise 17Lands only says that nothing changed
    lands.online = False
    assert Stats("Cube - New").rates_in("WU") == ({"A": 100}, 100)  # from the new file
    assert "If-modified-since" in lands.headers


def test_cubes_are_fetched_once_a_day(lands):
    cubes = load_cubes()
    lands.fetched.clear()
    assert load_cubes() == cubes and not lands.fetched
    os.utime(os.path.join(downloads.DATA, "cubes.json"), (0, 0))
    lands.online = False
    assert load_cubes() == cubes and lands.fetched  # offline: yesterday's


BOOSTERS = [
    {"code": code, "sheets": {"a": {"cards": dict.fromkeys(cards, 1)}}}
    for code, cards in (
        ("new-collector", ["new:1", "cmd:1"]),
        ("new-play", ["new:1", "arc:2", "arc:2:foil"]),
        ("old-play", ["old:1", "spg:1"]),
        ("old-play-arena", ["old:1", "arc:9"]),
    )
]


def test_bonus_cards():
    assert bonus_cards(BOOSTERS, "NEW") == ["ARC:2"]
    assert bonus_cards(BOOSTERS, "OLD") == ["ARC:9"]  # Arena's booster differs from the printed one
    assert bonus_cards(BOOSTERS, "XXX") == []


def test_bonus_cards_are_kept_for_when_the_download_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(downloads, "DATA", str(tmp_path))
    monkeypatch.setattr(downloads.threading, "Thread", lambda target, daemon: SimpleNamespace(start=target))
    monkeypatch.setattr(
        downloads.urllib.request,
        "urlopen",
        lambda request, timeout: io.BytesIO(gzip.compress(json.dumps(BOOSTERS).encode())),
    )
    assert Bonus("NEW").cards == ["ARC:2"]

    def offline(request, timeout):
        raise OSError

    monkeypatch.setattr(downloads.urllib.request, "urlopen", offline)
    assert Bonus("NEW").cards == ["ARC:2"]


def test_image_is_found_by_name_if_scryfall_lacks_the_id(tmp_path, monkeypatch):
    monkeypatch.setattr(downloads, "DATA", str(tmp_path))
    monkeypatch.setattr(
        downloads.threading, "Thread", lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args))
    )
    pictures = {downloads.CARD_IMAGE.format(1): b"by id", downloads.NAMED_IMAGE.format("Life%20//%20Death"): b"by name"}

    def urlopen(request, timeout):
        if request.full_url not in pictures:
            raise urllib.error.HTTPError(request.full_url, 404, "", {}, None)
        return io.BytesIO(pictures[request.full_url])

    monkeypatch.setattr(downloads.urllib.request, "urlopen", urlopen)
    images = Images()
    for grp, name, picture in (1, "Bolt", b"by id"), (2, "Life // Death", b"by name"), (3, "Unknown", None):
        card = SimpleNamespace(grp=grp, name=name)
        images.path(card)  # starts the download
        path = images.path(card)
        assert (Path(path).read_bytes() if path else None) == picture
    assert images.failed == {3}


def test_newer():
    assert newer("v0.0.10", "0.0.9")
    assert newer("v0.1.0", "0.0.9")
    assert not newer("v0.0.9", "0.0.9")
    assert not newer("v0.0.9", "0.0.10")


@pytest.fixture
def release(tmp_path, monkeypatch):
    """Version 0.0.9 is running and GitHub can't be reached until release(tag) is called."""
    replies = {}
    monkeypatch.setattr(downloads, "DATA", str(tmp_path / "data"))
    monkeypatch.setattr(downloads, "VERSION", "0.0.9")
    monkeypatch.setattr(
        downloads.urllib.request, "urlopen", lambda request, timeout: io.BytesIO(replies[request.full_url])
    )
    monkeypatch.setattr(downloads.threading.Thread, "start", lambda self: None)  # tests call its work directly

    def publish(tag):
        replies[downloads.RELEASES] = json.dumps(
            {
                "tag_name": tag,
                "assets": [
                    {"name": "other.zip", "browser_download_url": "https://x/other"},
                    {"name": "MTGA-Sidekick-Setup.exe", "browser_download_url": "https://x/setup"},
                ],
            }
        ).encode()
        replies.update({"https://x/setup": b"installer", "https://x/other": b"wrong file"})

    return publish


def test_no_update_for_the_running_version(release):
    release("v0.0.9")
    updater = Updater()
    updater.check()
    assert updater.button() is None


def test_update_is_only_downloaded_when_asked_to(release, tmp_path):
    release("v0.0.10")
    updater = Updater()
    updater.check()
    assert updater.button() == "Update to 0.0.10"
    assert not (tmp_path / "data").exists()
    updater.start()
    assert updater.button() == "Downloading..."
    updater.download()
    with open(updater.setup, "rb") as f:
        assert f.read() == b"installer"


def test_failed_download_can_be_tried_again(release, tmp_path):
    release("v0.0.10")
    updater = Updater()
    updater.check()
    updater.release["assets"][1]["browser_download_url"] = "https://x/gone"
    updater.download()
    assert updater.button() == "Update failed - click to try again"
    assert not updater.setup and not updater.busy
    assert (tmp_path / "data" / "error.log").exists()
    release("v0.0.10")
    updater.check()
    updater.download()
    assert updater.setup


def test_watch_goes_on_after_an_error(release, monkeypatch):
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            raise KeyboardInterrupt  # otherwise watch() would loop forever
        release("v0.0.10")

    monkeypatch.setattr(downloads.time, "sleep", sleep)
    updater = Updater()
    with pytest.raises(KeyboardInterrupt):
        updater.watch()
    assert waits == [3600, 3600]
    assert updater.button() == "Update to 0.0.10"


def test_install(release, monkeypatch):
    started = []
    monkeypatch.setattr(downloads.subprocess, "Popen", lambda args, env: started.append((args, env)))
    updater = Updater()
    updater.setup = "setup.exe"
    updater.install()
    ((args, env),) = started
    assert args[0] == "setup.exe" and "/VERYSILENT" in args
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert updater.setup is None
