import gzip
import io
import json

import pytest

from sidekick import downloads
from sidekick.downloads import Updater, newer, win_rates


def test_win_rates(monkeypatch):
    # 2 copies in a win, 1 in a loss -> 66.7%; B is below the sample limit.
    monkeypatch.setattr(downloads, "MIN_SAMPLE", 3)
    dump = "won,opening_hand_A,drawn_A,opening_hand_B,drawn_B\nTrue,1,1,0,1\nFalse,0,1,0,0\n"
    assert win_rates(io.BytesIO(gzip.compress(dump.encode()))) == {"A": pytest.approx(66.67, abs=0.01)}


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
    monkeypatch.setattr(downloads.urllib.request, "urlopen",
                        lambda request, timeout: io.BytesIO(replies[request.full_url]))
    monkeypatch.setattr(Updater, "__init__", lambda self: setattr(self, "setup", None))  # no background thread

    def publish(tag):
        replies[downloads.RELEASES] = json.dumps({"tag_name": tag, "assets": [
            {"name": "other.zip", "browser_download_url": "https://x/other"},
            {"name": "MTGA-Sidekick-Setup.exe", "browser_download_url": "https://x/setup"}]}).encode()
        replies.update({"https://x/setup": b"installer", "https://x/other": b"wrong file"})

    return publish


def test_no_update_for_the_running_version(release, tmp_path):
    release("v0.0.9")
    assert Updater().download() is None
    assert not (tmp_path / "data").exists()


def test_update_is_downloaded_after_a_failed_try(release, tmp_path, monkeypatch):
    waits = []

    def sleep(seconds):
        assert not waits, "still no update on the second try"  # otherwise watch() would loop forever
        waits.append(seconds)
        release("v0.0.10")

    monkeypatch.setattr(downloads.time, "sleep", sleep)
    updater = Updater()
    updater.watch()
    assert waits == [3600]
    assert (tmp_path / "data" / "error.log").exists()
    with open(updater.setup, "rb") as f:
        assert f.read() == b"installer"


def test_install(release, monkeypatch):
    started = []
    monkeypatch.setattr(downloads.subprocess, "Popen", lambda args, env: started.append((args, env)))
    updater = Updater()
    updater.setup = "setup.exe"
    updater.install()
    (args, env), = started
    assert args[0] == "setup.exe" and "/VERYSILENT" in args
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert updater.setup is None
