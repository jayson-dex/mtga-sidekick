"""What comes from the internet, cached in DATA: 17Lands win rates, booster contents, card images, overlay updates."""

import csv
import email.utils
import gzip
import io
import json
import os
import subprocess
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

import truststore

from sidekick import VERSION

# Python's own certificate check fails for GitHub on some PCs; Windows' check also fetches missing roots.
truststore.inject_into_ssl()

DATA = os.path.expandvars(r"%LOCALAPPDATA%\MTGA Sidekick")
GAME_DATA = "https://data.17landscapes.com/analysis_data/game_data/game_data_public.{}.{}.csv.gz"
EVENTS = "PremierDraftCombined", "PremierDraft"
SETS = "https://www.17lands.com/data/filters"
BOOSTERS = "https://raw.githubusercontent.com/taw/magic-sealed-data/master/sealed_basic_data.json"
CARD_IMAGE = "https://api.scryfall.com/cards/arena/{}?format=image&version=normal"
NAMED_IMAGE = "https://api.scryfall.com/cards/named?exact={}&format=image&version=normal"
RELEASES = "https://api.github.com/repos/jayson-dex/mtga-sidekick/releases/latest"
MIN_SAMPLE = 500  # games in hand; below this a win rate is mostly noise


def log_error():
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "error.log"), "a", encoding="utf-8") as f:
        f.write(traceback.format_exc() + "\n")


def win_rates(game_data):
    """17Lands game data (binary csv.gz file) -> {"rates": {card name: GIH WR in percent}, "pairs": the same for each
    two-color deck, like {"WU": {...}}, "averages": {"all": GIH WR of all cards together, "WU": ...},
    "decks": {"WU": game win rate of these decks, "WU+": the same with a splash, ...}}"""
    with io.TextIOWrapper(gzip.open(game_data), encoding="utf-8", newline="") as f:
        rows = csv.reader(f)
        head = next(rows)
        col = {name: i for i, name in enumerate(head)}
        won, colors, splash = col["won"], col["main_colors"], col["splash_colors"]  # main: without splashes
        cards = [(name[6:], i, col["opening_hand_" + name[6:]]) for name, i in col.items() if name.startswith("drawn_")]
        seen, wins = defaultdict(Counter), defaultdict(Counter)  # by the deck's colors
        games, won_games = Counter(), Counter()  # by the deck's colors, with a "+" for a splash
        for row in rows:
            deck = row[colors] + "+" * bool(row[splash])
            games[deck] += 1
            won_games[deck] += row[won] == "True"
            deck_seen, deck_wins = seen[row[colors]], wins[row[colors]]
            for name, drawn, opening in cards:
                if row[drawn] != "0" or row[opening] != "0":
                    n = int(float(row[drawn] or 0)) + int(float(row[opening] or 0))
                    deck_seen[name] += n
                    if row[won] == "True":
                        deck_wins[name] += n
    pairs = [deck for deck in seen if len(deck) == 2 and seen[deck].total()]
    seen["all"], wins["all"] = sum(seen.values(), Counter()), sum(wins.values(), Counter())

    def rates(deck):
        return {name: 100 * wins[deck][name] / n for name, n in seen[deck].items() if n >= MIN_SAMPLE}

    return {
        "rates": rates("all"),
        "pairs": {deck: rates(deck) for deck in pairs},
        "averages": {
            deck: 100 * wins[deck].total() / seen[deck].total() for deck in ["all", *pairs] if seen[deck].total()
        },
        "decks": {
            deck: 100 * won_games[deck] / n
            for deck, n in games.items()
            if len(deck.rstrip("+")) == 2 and n >= MIN_SAMPLE
        },
    }


class Stats:
    """Win rates of one set, loaded in the background and cached in DATA."""

    def __init__(self, set_code):
        self.set_code, self.rates, self.note = set_code, {}, "Loading 17Lands win rates..."
        self.pairs, self.averages, self.decks = {}, {}, {}  # see win_rates()
        threading.Thread(target=self.load, daemon=True).start()

    def load(self):
        path = os.path.join(DATA, f"{self.set_code}.json")
        outdated = False
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            outdated = "decks" not in data  # up to 0.1.0 the file only had the rates, then no deck win rates
            self.use(data if "pairs" in data else {"rates": data, "pairs": {}, "averages": {}})
        except (OSError, ValueError):
            pass
        try:
            fresh = self.download(os.path.getmtime(path) if self.rates and not outdated else None)
            if fresh:
                data, modified = fresh
                self.use(data)
                os.makedirs(DATA, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f)
                os.utime(path, (modified, modified))
            self.note = "" if self.rates else "No 17Lands data yet (published about 3 weeks after a set's release)"
        except Exception:  # a background thread has no one else to report to
            log_error()
            self.note = "" if self.rates else "Couldn't load 17Lands win rates"

    def use(self, data):
        self.rates, self.pairs, self.averages = data["rates"], data["pairs"], data["averages"]
        self.decks = data.get("decks", {})

    def rates_in(self, colors):
        """-> ({card name: GIH WR in decks of two colors, like "WU"}, their average), or None with too little data.
        Cards with too few games there are as far from the average as in all decks."""
        if not self.pairs.get(colors):
            return None
        average = self.averages[colors]
        shift = average - self.averages["all"]
        return {name: rate + shift for name, rate in self.rates.items()} | self.pairs[colors], average

    def download(self, cached):
        """-> (win_rates(), last modified), or None if there is no data or the cache is current"""
        for event in EVENTS:
            request = urllib.request.Request(
                GAME_DATA.format(self.set_code.replace(" ", "_"), event), headers={"User-Agent": "mtga-sidekick"}
            )
            if cached:
                request.add_header("If-Modified-Since", email.utils.formatdate(cached, usegmt=True))
            try:
                with urllib.request.urlopen(request, timeout=60) as reply:
                    modified = email.utils.parsedate_to_datetime(reply.headers["Last-Modified"]).timestamp()
                    return win_rates(io.BytesIO(reply.read())), modified
            except urllib.error.HTTPError as e:
                if e.code == 304:
                    return None
                if e.code not in (403, 404):
                    raise
        return None


def download_cubes():
    """-> {17Lands' name of a cube: its cards}, for those with public game data"""
    headers = {"User-Agent": "mtga-sidekick"}
    with urllib.request.urlopen(urllib.request.Request(SETS, headers=headers), timeout=60) as reply:
        names = [n for n in json.load(reply)["expansions"] if not n.isupper()]  # sets are codes like TDM
    cubes = {}
    for name in names:
        for event in EVENTS:
            try:
                url = GAME_DATA.format(name.replace(" ", "_"), event)
                request = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(request, timeout=60) as reply, gzip.open(reply) as data:
                    head = data.readline().decode("utf-8")  # only fetches the start of the file
            except urllib.error.HTTPError as e:
                if e.code not in (403, 404):
                    raise
            else:
                cubes[name] = [column[5:] for column in next(csv.reader([head])) if column.startswith("deck_")]
                break
    return cubes


def load_cubes():
    """download_cubes(), at most once a day"""
    path, cubes = os.path.join(DATA, "cubes.json"), {}
    try:
        with open(path, encoding="utf-8") as f:
            cubes = json.load(f)
        if time.time() - os.path.getmtime(path) < 24 * 3600:
            return cubes
    except (OSError, ValueError):
        pass
    try:
        cubes = download_cubes()
        os.makedirs(DATA, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cubes, f)
    except Exception:  # an old list is better than none
        log_error()
    return cubes


def find_cube(names, cubes):
    """The cube that has most of these cards, or None if all lack more than a fifth. Cubes change a little over time."""
    found = {cube: len(names & set(cards)) for cube, cards in cubes.items()}
    best = max(found, key=found.get, default=None)
    return best if best and found[best] >= 0.8 * len(names) else None


class Cube(Stats):
    """Cards and win rates of an event that isn't about one set. Recognized by its cards, as Arena's name for it
    says little."""

    def __init__(self, names):
        """names: cards seen in the event"""
        self.names, self.cards, self.status = names, [], "Loading this event's card list..."
        super().__init__(None)

    def load(self):
        cubes = load_cubes()
        self.set_code = find_cube(self.names, cubes)
        if self.set_code:
            self.cards = cubes[self.set_code]
            super().load()
        else:
            self.note = "17Lands has no data for this event yet"
            self.status = "No card list for this event yet: hand guesses off"

    def fits(self, names):
        """Can these cards be from the same event? Always while loading."""
        if self.cards:
            return find_cube(names, {"this": self.cards}) is not None
        return self.status.startswith("Loading")


def bonus_cards(boosters, set_code):
    """Cards from other sets in a set's draft boosters, as ['SOA:12', ...]. Arena's own booster comes first."""
    code = set_code.lower()
    sheets = {b["code"]: b["sheets"] for b in boosters}
    kind = next((k for k in ("-play-arena", "-arena", "-play", "-draft", "") if code + k in sheets), None)
    if kind is None:
        return []
    cards = {":".join(c.split(":")[:2]).upper() for sheet in sheets[code + kind].values() for c in sheet["cards"]}
    return sorted(c for c in cards if c.split(":")[0] != set_code)


class Bonus:
    """Bonus sheet cards of one set, loaded in the background and cached in DATA."""

    def __init__(self, set_code):
        self.set_code, self.cards = set_code, []
        threading.Thread(target=self.load, daemon=True).start()

    def load(self):
        path = os.path.join(DATA, f"{self.set_code}-bonus.json")
        try:
            with open(path, encoding="utf-8") as f:
                self.cards = json.load(f)
        except (OSError, ValueError):
            pass
        try:
            request = urllib.request.Request(
                BOOSTERS, headers={"User-Agent": "mtga-sidekick", "Accept-Encoding": "gzip"}
            )  # 1 MB, not 10
            with urllib.request.urlopen(request, timeout=60) as reply:
                data = reply.read()
            cards = bonus_cards(json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data), self.set_code)
            if cards and cards != self.cards:
                self.cards = cards
                os.makedirs(DATA, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(cards, f)
        except Exception:  # a background thread has no one else to report to
            log_error()


class Images:
    """Card images, fetched one at a time in the background and kept in DATA."""

    def __init__(self):
        self.failed, self.busy = set(), False

    def path(self, card):
        """Image file of a card, or None while it isn't available. Call again until it is."""
        path = os.path.join(DATA, "cards", f"{card.grp}.jpg")
        if os.path.exists(path):
            return path
        if not self.busy and card.grp not in self.failed:
            self.busy = True
            threading.Thread(target=self.load, args=(card, path), daemon=True).start()
        return None

    def load(self, card, path):
        try:
            try:
                data = self.download(CARD_IMAGE.format(card.grp))
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                # Scryfall lacks the Arena id of many older cards, like those only in cubes.
                data = self.download(NAMED_IMAGE.format(urllib.parse.quote(card.name)))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
        except Exception:  # a background thread has no one else to report to
            self.failed.add(card.grp)
            log_error()
        finally:
            self.busy = False

    def download(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": "mtga-sidekick", "Accept": "*/*"})
        with urllib.request.urlopen(request, timeout=15) as reply:
            return reply.read()


def newer(tag, version):
    """newer("v0.0.10", "0.0.9") -> True"""
    return [int(n) for n in tag.lstrip("v").split(".")] > [int(n) for n in version.split(".")]


class Updater:
    """Looks for a newer GitHub release every hour. Downloads its installer only when asked to."""

    def __init__(self):
        self.release = None  # GitHub's description of the newer release, once there is one
        self.setup = None  # path of the installer, once it is ready to run
        self.busy = self.failed = False
        if VERSION:
            threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        while True:
            try:
                self.check()
            except Exception:  # a background thread has no one else to report to
                log_error()
            time.sleep(3600)

    def check(self):
        with self.open(RELEASES, 15) as reply:
            release = json.load(reply)
        if newer(release["tag_name"], VERSION):
            self.release = release

    def open(self, url, timeout):
        request = urllib.request.Request(url, headers={"User-Agent": "mtga-sidekick"})
        return urllib.request.urlopen(request, timeout=timeout)

    def start(self):
        """Download the installer in the background."""
        if not self.busy:
            self.busy, self.failed = True, False
            threading.Thread(target=self.download, daemon=True).start()

    def download(self):
        try:
            asset = next(a for a in self.release["assets"] if a["name"] == "MTGA-Sidekick-Setup.exe")
            with self.open(asset["browser_download_url"], 60) as reply:
                data = reply.read()
            path = os.path.join(DATA, asset["name"])
            os.makedirs(DATA, exist_ok=True)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
            self.setup = path
        except Exception:  # a background thread has no one else to report to
            self.failed = True
            log_error()
        finally:
            self.busy = False

    def button(self):
        """-> text of the update button, or None without an update"""
        if not self.release:
            return None
        if self.busy:
            return "Downloading..."
        if self.failed:
            return "Update failed - click to try again"
        return f"Update to {self.release['tag_name'].lstrip('v')}"

    def install(self):
        """Starts the installer, which starts the new overlay when done. The caller must exit."""
        setup, self.setup = self.setup, None  # if it can't start, the button downloads it again
        # Without the reset, the new overlay would take itself for a child process of this one.
        subprocess.Popen(
            [setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
            env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
        )
