"""Draft and game state, built from the lines of Arena's log."""

import json
import re
from collections import Counter
from itertools import combinations

from sidekick.cards import LAND, covers, flash_grant, readable
from sidekick.downloads import Bonus, Cube, Stats
from sidekick.mana import COLOR_NAMES, COLORS, action_cost, can_pay, cost_symbols, produced

HASTE = 9
BASICS = {"Plains", "Island", "Swamp", "Mountain", "Forest"}
CONSTRUCTED = 60  # cards; Limited decks are smaller
# When a draft has settled on two colors: picks that fit them, and how many more than fit any other pair. In random
# samples of 10 cards from the final pools in 17Lands' data, that was the deck's pair 92% of the time.
PAIR_PICKS, PAIR_LEAD = 6, 2
PAIRS = [a + b for a, b in combinations(COLORS, 2)]  # "WU", "WB", ...: 17Lands' order of colors
SEEN_ZONES = {f"ZoneType_{z}" for z in ("Hand", "Battlefield", "Graveyard", "Exile", "Stack")}
SORCERY_SPEED = re.compile(
    r"as a sorcery|^(Station|Equip|Reconfigure|Saddle|Level up|Unearth|Embalm|Eternalize|Encore|Scavenge|Outlast)\b",
    re.IGNORECASE,
)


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


def parse_picks(line):
    """(draft id, {(pack, pick): card ids}) if the log line says what you picked, else None.
    Player drafts log each pick, bot drafts all so far with each pack; those have no id and one entry."""
    if "PickedCards" not in line and "DraftMakePick" not in line:
        return None
    line = line.replace("\\", "")
    made = re.search(r'"GrpIds": ?\[([\d, ]+)\]', line) if "==> EventPlayerDraftMakePick" in line else None
    cards = made or re.search(r'"PickedCards": ?\[([^\]]*)\]', line)
    if not cards:
        return None
    draft, *numbers = (re.search(rf'"{k}": ?"?([\w-]+)', line) for k in ("DraftId", "Pack", "Pick"))
    if made and not (draft and all(numbers)):
        return None
    key = tuple(int(n[1]) for n in numbers) if made else (0, 0)
    return draft[1] if made else None, {key: [int(g) for g in re.findall(r"\d+", cards[1])]}


def parse_pool(line):
    """Card ids of your pool in a Limited event that is still running, if the log line lists your events, else None.
    Arena lists them with each one's pool, your picks or sealed packs, when you log in or open the events: after
    a restart that is the only place your picks are."""
    if not re.search(r'"CardPool": ?\[\d', line):
        return None
    try:
        reply = json.loads(line[line.index("{") :])
    except ValueError:
        return None
    courses = reply.get("Courses") or [reply.get("Course", reply)] if isinstance(reply, dict) else []
    # shortcut: the last running Limited event if you are in several, upgrade if the log says which one is open
    pools = [
        c["CardPool"]
        for c in courses
        if isinstance(c, dict) and c.get("CurrentModule") != "Complete" and c.get("CardPool")
    ]
    return pools[-1] if pools else None


def parse_deck(line):
    """Card ids of your main deck, one per copy. Arena logs it when a game starts and after sideboarding."""
    cards = re.search(r'"deckCards": ?\[([\d, ]+)\]', line)
    return [int(g) for g in re.findall(r"\d+", cards[1])] if cards else None


class Game:
    def __init__(self, db):
        self.db = db
        self.me = None
        self.set_code = None
        self.pool, self.bonus, self.in_pool = {}, None, []
        self.cube = None  # instead of set_code and bonus in events that aren't about one set
        self.pack = None  # draft pack waiting for a pick, its cards in the order Arena shows them
        self.drafting = False  # is the draft on the screen?
        self.scene = None  # the screen Arena shows, like "Home" or "DeckBuilder"
        self.draft, self.picks = None, {}  # see parse_picks()
        self.chosen = None  # the pair the user picked for this draft, like "UR", instead of guess_pair()
        self.deck = []
        self.stats = None
        self.logs_off = False
        self.reset()

    def reset(self):
        self.objs, self.zones, self.players, self.actions = {}, {}, {}, []
        self.turn_of = self.turn = None
        self.cast = set()  # card ids of the opponent's spells this turn
        self.over = False

    def feed(self, line):
        """Apply one log line; yields after each game state so callers can look at it."""
        offered = parse_pack(line)
        picked = parse_picks(line)
        if picked:
            draft, picks = picked
            if draft and draft != self.draft:
                self.chosen = None
            # A pick can be logged twice, if Arena sends it again.
            self.draft, self.picks = draft, {**self.picks, **picks} if draft and draft == self.draft else picks
        if "DETAILED LOGS:" in line:
            self.logs_off = "DISABLED" in line
        scenes = re.search(r'"fromSceneName": ?"(\w*)", ?"toSceneName": ?"(\w*)"', line)
        if scenes:
            self.scene = scenes[2]
        if scenes and "Draft" in scenes[0]:
            self.drafting = "Draft" in scenes[2]
        if offered:
            draft = re.search(r'"draftId": ?"([^"]+)"', line)
            if draft and draft[1] != self.draft or offered[:2] == (1, 1):  # a new draft; its first pack may not show
                self.chosen = None
            if draft and draft[1] != self.draft:
                self.draft, self.picks = draft[1], {}
            self.pack, self.drafting = (*offered[:2], self.db.as_displayed(offered[2])), True
            self.rate_by(offered[2])
        pool = parse_pool(line)
        # In any order: the same picks as the draft logged keep the pair you chose.
        if pool and not self.drafting and sorted(pool) != sorted(g for grps in self.picks.values() for g in grps):
            self.draft, self.picks, self.chosen = None, {(0, 0): pool}, None
            self.rate_by(pool)
        elif re.search(r"==> \w*Draft(Make)?Pick\b", line):
            self.pack = None
        event = re.search(r'"eventId": ?"([^"]+)"', line)
        if event and "matchGameRoomStateChangedEvent" in line:
            self.pack = None
            self.load_set(event[1])
        deck = parse_deck(line)
        if deck:
            self.deck = deck
            if not self.set_code:
                self.cube = self.find_cube(deck) if len(deck) < CONSTRUCTED else None
        if '"greToClientEvent"' not in line:
            return
        try:
            messages = json.loads(line[line.index("{") :])["greToClientEvent"]["greToClientMessages"]
        except (ValueError, KeyError):
            return
        for m in messages:
            if m["type"] == "GREMessageType_ConnectResp":
                self.me = m["systemSeatIds"][0]
            if "gameStateMessage" in m:
                self.apply(m["gameStateMessage"])
                yield m["gameStateMessage"]

    def pair(self):
        """The two colors to rate a draft by, like "WU": the ones the user picked, else guess_pair()."""
        return self.chosen or self.guess_pair()

    def guess_pair(self):
        """The two colors you are drafting, like "WU", or None while that is open. Colorless picks don't count."""
        fits, pair = dict.fromkeys(PAIRS, 0), None
        for card in (self.db.card(grp) for grps in self.picks.values() for grp in grps):
            if card and card.colors:
                for colors in fits:
                    fits[colors] += card.colors <= set(colors)
            best, second = sorted(fits, key=fits.get, reverse=True)[:2]
            if fits[best] >= PAIR_PICKS and fits[best] - fits[second] >= PAIR_LEAD:
                pair = best
            elif pair != best or fits[best] == fits[second]:
                pair = None  # not as soon as the lead is below PAIR_LEAD, or the rates would change back and forth
        return pair

    def rate_by(self, grps):
        """Load the win rates of the set or cube of these cards: a draft pack or a sealed pool."""
        code = self.db.set_of(grps)
        # The last cards of a pack can all be from a bonus sheet; a new draft starts with a big pack.
        if code and (not self.stats or self.stats.set_code != code and len(grps) >= 8):
            self.stats = Stats(code)
        elif not code and (not self.stats or len(grps) >= 8):
            self.stats = self.cube = self.find_cube(grps)

    def find_cube(self, grps):
        names = {c.name for c in map(self.db.card, grps) if c and c.name not in BASICS}
        return self.cube if self.cube and self.cube.fits(names) else Cube(names)

    def load_set(self, event):
        code = next(
            (t for t in event.split("_") if self.db.query("select 1 from Cards where ExpansionCode=? limit 1", (t,))),
            None,
        )
        if code == self.set_code:
            return
        self.set_code = code
        self.bonus = Bonus(code) if code else None
        self.pool, self.in_pool = self.db.pool(code) if code else {}, []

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
        turn = g.get("turnInfo", {}).get("turnNumber", self.turn)
        if turn != self.turn:
            self.turn, self.cast = turn, set()
        self.cast |= {
            o["grpId"]
            for o in g.get("gameObjects", [])
            if self.zones.get(o.get("zoneId"), {}).get("type") == "ZoneType_Stack"
            and o.get("type") != "GameObjectType_Ability"
            and o.get("ownerSeatId") != self.me
        }
        if "actions" in g:
            self.actions = g["actions"]
        if g.get("gameInfo", {}).get("stage") == "GameStage_GameOver":
            self.over = True

    def active(self):
        return self.me is not None and bool(self.objs) and not self.over

    def zone(self, kind):
        """Instance ids in one of the opponent's own zones."""
        return [
            i
            for z in self.zones.values()
            if z["type"] == kind and z.get("ownerSeatId") not in (None, self.me)
            for i in z.get("objectInstanceIds", [])
        ]

    def library(self):
        """-> (cards in your library, {name: copies that can still be in it})"""
        left = Counter(c.name for c in map(self.db.card, self.deck) if c)
        size = 0
        for z in self.zones.values():
            ids = z.get("objectInstanceIds", [])
            if z["type"] == "ZoneType_Library" and z.get("ownerSeatId") == self.me:
                size = len(ids)
            if z["type"] not in SEEN_ZONES:
                continue
            for obj in (self.objs[i] for i in ids if i in self.objs):
                card = self.db.card(obj["grpId"])
                if obj.get("ownerSeatId") != self.me or obj.get("type") != "GameObjectType_Card" or not card:
                    continue
                # A transformed card, or one cast as its other half, carries that face's id.
                # shortcut: a permanent that became a copy counts as the copied card, upgrade by tracking first-seen ids
                names = [card.name] + [f.name for f in map(self.db.card, card.faces) if f]
                name = next((n for n in names if left[n] > 0), None)
                if name:
                    left[name] -= 1
        return size, +left

    def opp_actions(self, kind):
        for a in self.actions:
            obj = self.objs.get(a["action"].get("instanceId"))
            if a.get("seatId") != self.me and a["action"]["actionType"] == kind and obj:
                yield a["action"], obj

    def usable(self, obj, ability_text):
        """False if the ability needs {T} and its source can't tap."""
        if "{oT}" not in ability_text.split(":")[0]:
            return True
        sick = (
            obj.get("hasSummoningSickness")
            and "CardType_Creature" in obj.get("cardTypes", [])
            and HASTE not in [u["grpId"] for u in obj.get("uniqueAbilities", [])]
        )
        return not obj.get("isTapped") and not sick

    def fast(self, ability_text):
        """Can the opponent activate this at instant speed now?"""
        return not SORCERY_SPEED.search(ability_text) and not (
            "only during your turn" in ability_text and self.turn_of == self.me
        )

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
                (new[i] if i < len(new) else set()) | (old[i] if i < len(old) else set()) for i in range(size)
            ]
        opp = next((p for s, p in self.players.items() if s != self.me), {})
        for n, m in enumerate(opp.get("manaPool", [])):
            color = COLOR_NAMES.get(m["color"].split("_")[1], "C")
            sources[f"pool{n}"] = [{color}] * m.get("count", 1)
        return sources

    def without_any_color(self, units):
        """The units, with those of any color cut down to the colors the opponent's other lands make, tapped or not."""
        every, colors = set(COLORS), set()
        for action, obj in self.opp_actions("ActionType_Activate_Mana"):
            card = self.db.card(obj["grpId"])
            if card and LAND in card.types:
                for unit in produced(self.db.ability(action.get("abilityGrpId"))[0]):
                    if not unit >= every:
                        colors |= unit & every
        return [(u - every) | colors if colors and u >= every else u for u in units]

    def flash_grants(self):
        """[(kinds of spells, discount)] the opponent's permanents let them cast at instant speed now"""
        cast = [c for c in map(self.db.card, self.cast) if c]
        out = []
        for obj in self.objs.values():
            if (
                self.zones.get(obj.get("zoneId"), {}).get("type") != "ZoneType_Battlefield"
                or obj.get("controllerSeatId", obj.get("ownerSeatId")) == self.me
            ):
                continue
            for a in obj.get("uniqueAbilities", []):
                grant = flash_grant(self.db.ability(a["grpId"])[0])
                if grant and not (grant[1] and any(covers(grant[0], c) for c in cast)):
                    out.append((grant[0], grant[2]))
        return out

    def view(self, ignore_any=False):
        """-> dict with mana (what each open mana can be), sure [(text, card)], maybe [(card, note, mana needed, symbols)]
        ignore_any: for maybe, mana of any color only counts as the colors of the opponent's lands"""
        source = self.bonus if self.set_code else self.cube
        cards = source.cards if source else []
        if cards != self.in_pool:  # they arrive in the background
            self.pool = self.db.pool(self.set_code, cards) if self.set_code else self.db.named(cards)
            self.in_pool = cards
        sources = self.mana()
        units = [u for s in sources.values() for u in s]
        grants = self.flash_grants()

        def now(card):
            """The card with the speed and cost the opponent's permanents give it."""
            less = [discount for kinds, discount in grants if covers(kinds, card)]
            generic, pips = card.cost
            return card._replace(instant=card.instant or bool(less), cost=(max(0, generic - sum(less)), pips))

        sure = {}  # text -> card; the same play from two copies is listed once

        for kind in ("ActionType_Activate", "ActionType_Cast"):
            for action, obj in self.opp_actions(kind):
                card = self.db.card(obj["grpId"])
                text, loyalty = self.db.ability(action.get("abilityGrpId"))
                if not card:
                    continue
                if kind == "ActionType_Cast":
                    ok, own_units = now(card).instant, units
                else:
                    head = text.split(":")[0]
                    ok = not loyalty and self.fast(text) and self.usable(obj, text)
                    spent = "{oT}" in head or "Sacrifice CARDNAME" in head
                    own_units = [u for i, s in sources.items() if not (spent and i == obj["instanceId"]) for u in s]
                if ok and can_pay(action_cost(action), own_units):
                    zone = self.zones.get(obj.get("zoneId"), {}).get("type", "").replace("ZoneType_", "").lower()
                    detail = "cast" if kind == "ActionType_Cast" else readable(text, card.name)
                    sure[f"{card.name} ({zone}): {detail}"] = card

        hand = self.zone("ZoneType_Hand")
        known = [self.db.card(self.objs[i]["grpId"]) for i in hand if i in self.objs]
        sure.update(
            {f"{c.name} (in hand)": c for c in (now(c) for c in known if c) if c.instant and can_pay(c.cost, units)}
        )

        sure.update(
            {
                f"{c.name} (hand): {readable(text, c.name)}": c
                for c in known
                if c
                for cost, text in c.hand
                if self.fast(text) and can_pay(cost, units)
            }
        )

        guessed = self.without_any_color(units) if ignore_any else units
        hidden = len(hand) - len(known)
        maybe = []
        for c in map(now, self.pool.values()):
            if not hidden:
                continue
            maybe += [
                (c, readable(text, c.name), cost[0] + len(cost[1]), cost_symbols(cost))
                for cost, text in c.hand
                if self.fast(text) and can_pay(cost, guessed)
            ]
            if not c.instant:
                continue
            note, generic = "", c.cost[0]
            if not can_pay(c.cost, guessed):
                generic = max(0, generic - c.discount)
                if not c.discount or not can_pay((generic, c.cost[1]), guessed):
                    continue
                note = "if discounted"
            maybe.append((c, note, generic + len(c.cost[1]), c.symbols))
        return {
            "mana": units,
            "hand": len(hand),
            "sure": list(sure.items()),
            "maybe": sorted(maybe, key=lambda m: m[0].name),
        }
