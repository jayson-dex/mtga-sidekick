"""MTG Arena Limited overlay: 17Lands win rates while drafting, opponent's instant-speed plays in games.

overlay.py                  runs in the background, shows itself while Arena is the active window
overlay.py --replay LOG     check the instant list against what opponents really cast in LOG

Only reads Arena's log and card database. Win rates are computed from 17Lands' public game data
(CC BY 4.0, https://www.17lands.com/public_datasets), downloaded once per set.
Card images come from Scryfall when the mouse rests on a card name.
"""
import csv
import email.utils
import glob
import gzip
import io
import json
import os
import re
import sqlite3
import sys
import threading
import traceback
import urllib.error
import urllib.request
from collections import Counter, namedtuple
from contextlib import closing

LOG = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Wizards Of The Coast\MTGA\Player.log")
DATA = os.path.expandvars(r"%LOCALAPPDATA%\MTGA Overlay")
GAME_DATA = "https://data.17landscapes.com/analysis_data/game_data/game_data_public.{}.{}.csv.gz"
CARD_IMAGE = "https://api.scryfall.com/cards/arena/{}?format=image&version=normal"
MIN_SAMPLE = 500  # games in hand; below this a win rate is mostly noise

COLORS = "WUBRG"
COLOR_NAMES = {"White": "W", "Blue": "U", "Black": "B", "Red": "R", "Green": "G"}
INSTANT, LAND, FLASH, HASTE = "4", "5", "7", 9
SORCERY_SPEED = re.compile(
    r"as a sorcery|^(Station|Equip|Reconfigure|Saddle|Level up|Unearth|Embalm|Eternalize|Encore|Scavenge|Outlast)\b", re.I)

# hand: [(cost, text)] of abilities activated by discarding the card
Card = namedtuple("Card", "grp name types colors cost instant discount hand")


# ---------- mana ----------

def parse_cost(text):
    """'o2oUo(W/B)' -> (2, [{'U'}, {'W','B'}]). X counts as 0."""
    generic, pips = 0, []
    for sym in re.findall(r"o(\([^)]*\)|\d+|[A-Z])", text):
        if sym.isdigit():
            generic += int(sym)
        elif sym != "X":
            # A '2' or 'P' alternative (2/W, W/P) is ignored: only the colored half counts.
            pips.append(set(sym) & set(COLORS + "C"))
    return generic, [p for p in pips if p]


def can_pay(cost, units):
    """units: one set of producible colors per available mana."""
    generic, pips = cost
    if len(units) < generic + len(pips):
        return False
    used = {}

    def place(i, tried):
        for j, unit in enumerate(units):
            if j not in tried and unit & pips[i]:
                tried.add(j)
                if j not in used or place(used[j], tried):
                    used[j] = i
                    return True
        return False

    return all(place(i, set()) for i in range(len(pips)))


def produced(text):
    """Mana one activation yields, as a list of color sets."""
    out = text.split("Add ", 1)[-1].split(".")[0]
    runs = re.findall(r"(?:\{o[WUBRGC]\})+", out)
    if not runs:
        return [set(COLORS)]  # "one mana of any color" and similar
    if len(runs) > 1:  # "{oU} or {oR}"
        return [set(re.findall(r"[WUBRGC]", "".join(runs)))]
    return [{c} for c in re.findall(r"[WUBRGC]", runs[0])]


def hand_abilities(texts):
    """{id: rules text} of one card -> {id: text} of those used by discarding it. Plain cycling is left out."""
    cycled = " ".join(t for t in texts.values() if re.match(r"When you cycle (CARDNAME|this card)", t))
    out = {}
    for aid, text in texts.items():
        if re.search(r"discard (CARDNAME|this card)\b[^:\"]*:", text, re.I):
            out[aid] = text
        elif cycled and re.match(r"[\w ]*cycling\b", text, re.I):
            out[aid] = f"{text}. {cycled}"
    return out


# ---------- card data ----------

class CardDB:
    def __init__(self, log):
        # Arena writes its own install folder into the first lines of its log.
        with open(log, encoding="utf-8", errors="replace") as f:
            found = re.search(r"Mono path\[0\] = '(.+)/Managed'", f.read(5000))
        if not found:
            raise FileNotFoundError("Arena install folder not in log")
        self.files = os.path.join(glob.escape(found[1]), "Downloads", "Raw", "Raw_CardDatabase_*.mtga")
        self.cards, self.texts = {}, {}
        self.query("select GrpId from Cards limit 1")  # fails while Arena is updating

    def query(self, sql, args=()):
        """Opens the file per lookup: a lasting handle would stop Arena replacing it in an update."""
        files = glob.glob(self.files)
        if not files:
            raise FileNotFoundError(self.files)
        path = max(files, key=os.path.getmtime).replace("\\", "/")
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as con:
            return con.execute(sql, args).fetchall()

    def loc(self, loc_id):
        rows = self.query("select Loc from Localizations_enUS where LocId=? order by Formatted", (loc_id,))
        return re.sub(r"<[^>]+>", "", rows[0][0]) if rows and rows[0][0] else ""

    def ability(self, aid):
        if aid not in self.texts:
            rows = self.query("select TextId, LoyaltyCost from Abilities where Id=?", (aid,))
            self.texts[aid] = (self.loc(rows[0][0]), bool(rows[0][1])) if rows else ("", False)
        return self.texts[aid]

    def card(self, grp):
        if grp not in self.cards:
            rows = self.query(
                "select TitleId, Types, Colors, OldSchoolManaText, AbilityIds from Cards where GrpId=?", (grp,))
            if not rows:
                return None
            title, types, colors, mana, abilities = rows[0]
            types = types.split(",")
            ids = [a.split(":")[0] for a in abilities.split(",") if a]
            cost = parse_cost(mana)
            discount = 0
            for a in ids:
                m = re.search(r"This spell costs \{o(\w+)\} less to cast( for each)?", self.ability(int(a))[0])
                if m:
                    discount = cost[0] if m[2] or not m[1].isdigit() else int(m[1])
            hand = [(parse_cost(self.query("select OldSchoolManaText from Abilities where Id=?", (a,))[0][0] or ""), text)
                    for a, text in hand_abilities({int(a): self.ability(int(a))[0] for a in ids}).items()]
            self.cards[grp] = Card(
                grp, self.loc(title), types, {COLORS[int(c) - 1] for c in colors.split(",") if c},
                cost, INSTANT in types or FLASH in ids, discount, hand)
        return self.cards[grp]

    def pool(self, set_code):
        """Cards of a set by name, without lands that only tap for mana or the like."""
        rows = self.query(
            "select GrpId from Cards where ExpansionCode=? and IsToken=0 and IsPrimaryCard=1", (set_code,))
        cards = {c.name: c for c in (self.card(r[0]) for r in rows)}
        # Halves castable from hand: split 5, Adventure 7, modal back 9, Omen 17. They borrow the whole card's image.
        halves = self.query(
            "select GrpId, LinkedFaceGrpIds from Cards where ExpansionCode=? and IsToken=0 and IsPrimaryCard=0 "
            "and LinkedFaceType in (5, 7, 9, 17)", (set_code,))
        for grp, whole in halves:
            half = self.card(grp)
            if half.instant and whole:
                cards.setdefault(half.name, half._replace(grp=int(whole.split(",")[0])))
        return {n: c for n, c in cards.items() if LAND not in c.types or c.hand}

    def set_of(self, grps):
        """The set most of these cards belong to."""
        rows = self.query(
            f"select ExpansionCode from Cards where GrpId in ({','.join('?' * len(grps))})", grps)
        return Counter(r[0] for r in rows).most_common(1)[0][0] if rows else None


def win_rates(game_data):
    """17Lands game data (binary csv.gz file) -> {card name: GIH WR in percent}"""
    with io.TextIOWrapper(gzip.open(game_data), encoding="utf-8", newline="") as f:
        rows = csv.reader(f)
        head = next(rows)
        col = {name: i for i, name in enumerate(head)}
        won = col["won"]
        cards = [(name[6:], i, col["opening_hand_" + name[6:]])
                 for name, i in col.items() if name.startswith("drawn_")]
        seen, wins = Counter(), Counter()
        for row in rows:
            for name, drawn, opening in cards:
                if row[drawn] != "0" or row[opening] != "0":
                    n = int(float(row[drawn] or 0)) + int(float(row[opening] or 0))
                    seen[name] += n
                    if row[won] == "True":
                        wins[name] += n
    return {name: 100 * wins[name] / n for name, n in seen.items() if n >= MIN_SAMPLE}


class Stats:
    """Win rates of one set, loaded in the background and cached in DATA."""

    def __init__(self, set_code):
        self.set_code, self.rates, self.note = set_code, {}, "Loading 17Lands win rates..."
        threading.Thread(target=self.load, daemon=True).start()

    def load(self):
        path = os.path.join(DATA, f"{self.set_code}.json")
        try:
            with open(path, encoding="utf-8") as f:
                self.rates = json.load(f)
        except (OSError, ValueError):
            pass
        try:
            fresh = self.download(os.path.getmtime(path) if self.rates else None)
            if fresh:
                self.rates, modified = fresh
                os.makedirs(DATA, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(self.rates, f)
                os.utime(path, (modified, modified))
            self.note = "" if self.rates else "No 17Lands data yet (published about 3 weeks after a set's release)"
        except Exception:  # a background thread has no one else to report to
            log_error()
            self.note = "" if self.rates else "Couldn't load 17Lands win rates"

    def download(self, cached):
        """-> (rates, last modified), or None if there is no data or the cache is current"""
        for event in ("PremierDraftCombined", "PremierDraft"):
            request = urllib.request.Request(
                GAME_DATA.format(self.set_code, event), headers={"User-Agent": "mtga-overlay"})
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


class Images:
    """Card images, fetched one at a time in the background and kept in DATA."""

    def __init__(self):
        self.failed, self.busy = set(), False

    def path(self, grp):
        """Image file of a card, or None while it isn't available. Call again until it is."""
        path = os.path.join(DATA, "cards", f"{grp}.jpg")
        if os.path.exists(path):
            return path
        if not self.busy and grp not in self.failed:
            self.busy = True
            threading.Thread(target=self.load, args=(grp, path), daemon=True).start()
        return None

    def load(self, grp, path):
        try:
            request = urllib.request.Request(
                CARD_IMAGE.format(grp), headers={"User-Agent": "mtga-overlay", "Accept": "*/*"})
            with urllib.request.urlopen(request, timeout=15) as reply:
                data = reply.read()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
        except Exception:  # a background thread has no one else to report to
            self.failed.add(grp)
            log_error()
        finally:
            self.busy = False


def log_error():
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "error.log"), "a", encoding="utf-8") as f:
        f.write(traceback.format_exc() + "\n")


def parse_pack(line):
    """(pack, pick, card ids) if the log line offers a draft pack, else None."""
    if "PackCards" not in line and "DraftPack" not in line:
        return None
    line = line.replace("\\", "")  # bot drafts nest JSON inside a JSON string
    human = re.search(r'"PackCards": ?"([\d,]+)"', line)
    cards = human or re.search(r'"DraftPack": ?\[([^\]]+)\]', line)
    keys, first = (("SelfPack", "SelfPick"), 0) if human else (("PackNumber", "PickNumber"), 1)
    numbers = [re.search(rf'"{k}": ?(\d+)', line) for k in keys]
    if not cards or not all(numbers):
        return None
    pack, pick = (int(n[1]) + first for n in numbers)
    return pack, pick, [int(g) for g in re.findall(r"\d+", cards[1])]


# ---------- game state ----------

class Game:
    def __init__(self, db):
        self.db = db
        self.me = None
        self.set_code = None
        self.pool = {}
        self.pack = None  # draft pack waiting for a pick
        self.stats = None
        self.logs_off = False
        self.reset()

    def reset(self):
        self.objs, self.zones, self.players, self.actions = {}, {}, {}, []
        self.turn_of = None
        self.over = False

    def feed(self, line):
        """Apply one log line; yields after each game state so callers can look at it."""
        offered = parse_pack(line)
        if "DETAILED LOGS:" in line:
            self.logs_off = "DISABLED" in line
        if offered:
            self.pack = offered
            code = self.db.set_of(offered[2])
            if code and (not self.stats or self.stats.set_code != code):
                self.stats = Stats(code)
        elif re.search(r"==> \w*Draft(Make)?Pick\b", line):
            self.pack = None
        event = re.search(r'"eventId": ?"([^"]+)"', line)
        if event and "matchGameRoomStateChangedEvent" in line:
            self.pack = None
            self.load_set(event[1])
        if '"greToClientEvent"' not in line:
            return
        try:
            messages = json.loads(line[line.index("{"):])["greToClientEvent"]["greToClientMessages"]
        except (ValueError, KeyError):
            return
        for m in messages:
            if m["type"] == "GREMessageType_ConnectResp":
                self.me = m["systemSeatIds"][0]
            if "gameStateMessage" in m:
                self.apply(m["gameStateMessage"])
                yield m["gameStateMessage"]

    def load_set(self, event):
        code = next((t for t in event.split("_")
                     if self.db.query("select 1 from Cards where ExpansionCode=? limit 1", (t,))), None)
        if code == self.set_code:
            return
        self.set_code = code
        self.pool = self.db.pool(code) if code else {}

    def apply(self, g):
        if g.get("type") == "GameStateType_Full":
            self.reset()
        for z in g.get("zones", []):
            self.zones[z["zoneId"]] = z
        for o in g.get("gameObjects", []):
            self.objs[o["instanceId"]] = o
        for i in g.get("diffDeletedInstanceIds", []):
            self.objs.pop(i, None)
        for p in g.get("players", []):
            self.players[p["systemSeatNumber"]] = p
        self.turn_of = g.get("turnInfo", {}).get("activePlayer", self.turn_of)
        if "actions" in g:
            self.actions = g["actions"]
        if g.get("gameInfo", {}).get("stage") == "GameStage_GameOver":
            self.over = True

    def active(self):
        return self.me is not None and bool(self.objs) and not self.over

    def zone(self, kind):
        """Instance ids in one of the opponent's own zones."""
        return [i for z in self.zones.values()
                if z["type"] == kind and z.get("ownerSeatId") not in (None, self.me)
                for i in z.get("objectInstanceIds", [])]

    def opp_actions(self, kind):
        for a in self.actions:
            obj = self.objs.get(a["action"].get("instanceId"))
            if a.get("seatId") != self.me and a["action"]["actionType"] == kind and obj:
                yield a["action"], obj

    def usable(self, obj, ability_text):
        """False if the ability needs {T} and its source can't tap."""
        if "{oT}" not in ability_text.split(":")[0]:
            return True
        sick = (obj.get("hasSummoningSickness") and "CardType_Creature" in obj.get("cardTypes", [])
                and HASTE not in [u["grpId"] for u in obj.get("uniqueAbilities", [])])
        return not obj.get("isTapped") and not sick

    def fast(self, ability_text):
        """Can the opponent activate this at instant speed now?"""
        return (not SORCERY_SPEED.search(ability_text)
                and not ("only during your turn" in ability_text and self.turn_of == self.me))

    def mana(self):
        """Instance id -> color sets it can produce now."""
        sources = {}
        for action, obj in self.opp_actions("ActionType_Activate_Mana"):
            text = self.db.ability(action.get("abilityGrpId"))[0]
            # shortcut: mana abilities that cost mana are ignored, upgrade if a set leans on filter lands
            if action.get("manaCost") or not self.usable(obj, text):
                continue
            new, old = produced(text), sources.get(obj["instanceId"], [])
            size = max(len(new), len(old))
            # A permanent with several mana abilities can use any one of them.
            sources[obj["instanceId"]] = [
                (new[i] if i < len(new) else set()) | (old[i] if i < len(old) else set()) for i in range(size)]
        opp = next((p for s, p in self.players.items() if s != self.me), {})
        for n, m in enumerate(opp.get("manaPool", [])):
            color = COLOR_NAMES.get(m["color"].split("_")[1], "C")
            sources[f"pool{n}"] = [{color}] * m.get("count", 1)
        return sources

    def view(self):
        """-> dict with mana (int), sure [(text, card)], maybe [(card, note)]"""
        sources = self.mana()
        units = [u for s in sources.values() for u in s]
        sure = {}  # text -> card; the same play from two copies is listed once

        for kind in ("ActionType_Activate", "ActionType_Cast"):
            for action, obj in self.opp_actions(kind):
                card = self.db.card(obj["grpId"])
                text, loyalty = self.db.ability(action.get("abilityGrpId"))
                if not card:
                    continue
                if kind == "ActionType_Cast":
                    ok, own_units = card.instant, units
                else:
                    head = text.split(":")[0]
                    ok = not loyalty and self.fast(text) and self.usable(obj, text)
                    spent = "{oT}" in head or "Sacrifice CARDNAME" in head
                    own_units = [u for i, s in sources.items()
                                 if not (spent and i == obj["instanceId"]) for u in s]
                if ok and can_pay(action_cost(action), own_units):
                    zone = self.zones.get(obj.get("zoneId"), {}).get("type", "").replace("ZoneType_", "").lower()
                    detail = "cast" if kind == "ActionType_Cast" else readable(text, card.name)
                    sure[f"{card.name} ({zone}): {detail}"] = card

        hand = self.zone("ZoneType_Hand")
        known = [self.db.card(self.objs[i]["grpId"]) for i in hand if i in self.objs]
        sure.update({f"{c.name} (in hand)": c for c in known
                     if c and c.instant and can_pay(c.cost, units)})

        sure.update({f"{c.name} (hand): {readable(text, c.name)}": c for c in known if c
                     for cost, text in c.hand if self.fast(text) and can_pay(cost, units)})

        hidden = len(hand) - len(known)
        maybe = []
        for c in self.pool.values():
            if not hidden:
                continue
            maybe += [(c, readable(text, c.name)) for cost, text in c.hand
                      if self.fast(text) and can_pay(cost, units)]
            if not c.instant:
                continue
            note = ""
            if not can_pay(c.cost, units):
                if not c.discount or not can_pay((max(0, c.cost[0] - c.discount), c.cost[1]), units):
                    continue
                note = "if discounted"
            maybe.append((c, note))
        return {"mana": len(units), "hand": len(hand), "sure": list(sure.items()),
                "maybe": sorted(maybe, key=lambda m: m[0].name)}


def readable(text, name):
    """'{2oB}: CARDNAME ...' -> '{2}{B}: <name> ...'"""
    text = text.replace("CARDNAME", name)
    return re.sub(r"\{([^}]+)\}", lambda m: "".join(f"{{{s}}}" for s in m[1].split("o") if s), text)


def action_cost(action):
    generic, pips = 0, []
    for part in action.get("manaCost", []):
        names = [c.split("_")[1] for c in part["color"]]
        colors = {COLOR_NAMES.get(n, "C" if n == "Colorless" else "") for n in names} - {""}
        if colors:
            pips += [colors] * part["count"]
        elif names != ["X"]:
            generic += part["count"]
    return generic, pips


# ---------- front ends ----------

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


def render_pack(game):
    pack, pick, grps = game.pack
    rates = game.stats.rates if game.stats else {}
    rows = [(rates.get(c.name.split(" // ")[0]), c) for c in map(game.db.card, grps) if c]
    rows.sort(key=lambda row: -(row[0] or 0))
    out = [(f"Pack {pack}, pick {pick}", None),
           ("Win rates when drawn: data from 17Lands (17lands.com/public_datasets)", None), ("", None)]
    if game.stats and game.stats.note:
        out += [(game.stats.note, None), ("", None)]
    for rate, card in rows:
        colors = "".join(c for c in COLORS if c in card.colors) or "-"
        out.append((f"{f'{rate:.1f}%' if rate else '-':>6}  {colors:<5}  {card.name}", card))
    return out


def shorten(text):
    return text if len(text) < 90 else text[:87] + "..."


def render(game):
    """The overlay's lines as (text, card or None)."""
    if game.logs_off:
        return [("Arena's detailed logs are off. In Arena: Options > Account >", None),
                ("Detailed Logs (Plugin Support), then restart Arena.", None)]
    if game.pack:
        return render_pack(game)
    if not game.active():
        return [("Waiting for a draft pack or a game...", None)]
    v = game.view()
    out = [(f"Opponent: {v['mana']} open mana, {v['hand']} cards in hand", None)]
    if v["sure"]:
        out += [("", None), ("ON BOARD / KNOWN", None)]
        out += [(shorten(t), card) for t, card in v["sure"]]
    if not game.set_code:
        out += [("", None), ("Not a Limited event: hand guesses off", None)]
    elif v["maybe"]:
        out += [("", None), ("POSSIBLE IN HAND", None)]
        out += [(shorten(card.name + (f"  ({note})" if note else "")), card) for card, note in v["maybe"]]
    elif not v["sure"]:
        out += [("", None), ("Nothing found at this mana", None)]
    return out


def run_overlay():
    import ctypes
    import tkinter as tk
    from PIL import Image, ImageTk
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    ERROR_ALREADY_EXISTS = 183
    kernel32.CreateMutexW(None, False, "MTGA Overlay")  # held until this process ends
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        return
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    game, tail, shown, folded = None, None, False, False

    bar = tk.Tk()  # drag handle; the text window below it lets clicks through to Arena
    body = tk.Toplevel(bar)
    preview = tk.Toplevel(bar)  # card image next to the line under the mouse
    for w in (bar, body, preview):
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 1 if w is preview else 0.85)
    handle = tk.Label(bar, text="MTGA overlay - drag me, right-click to fold",
                      bg="#444", fg="white", font=("Segoe UI", 9), padx=8)
    handle.pack(fill="both")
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

    def update():
        nonlocal game, tail
        arena = user32.FindWindowW("UnityWndClass", "MTGA")
        if not arena:
            game = None
            if shown:
                show(False)
            return 2000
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


def replay(path):
    """For every instant/flash card an opponent cast from hand: did the list right before contain it?"""
    game, hits, misses, last, on_stack = Game(CardDB(path)), 0, [], None, set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            for state in game.feed(line):
                if state.get("type") == "GameStateType_Full":
                    last, on_stack = None, set()
                for o in state.get("gameObjects", []):
                    zone = game.zones.get(o.get("zoneId"), {}).get("type")
                    if (zone != "ZoneType_Stack" or o["type"] != "GameObjectType_Card"
                            or o["ownerSeatId"] == game.me or o["instanceId"] in on_stack):
                        continue
                    on_stack.add(o["instanceId"])
                    card = game.db.card(o["grpId"])
                    if card and card.instant and last:
                        names = {c.name for c, _ in last["maybe"]} | {c.name for _, c in last["sure"]}
                        if card.name in names:
                            hits += 1
                        else:
                            misses.append((card.name, card.cost, f"mana {last['mana']}", state["gameStateId"]))
                if game.active():
                    last = game.view()
    print(f"{path}\n  listed before cast: {hits}, missed: {len(misses)}")
    for m in misses:
        print("  MISSED", *m)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--replay":
        replay(sys.argv[2])
    else:
        run_overlay()
