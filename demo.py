"""Try the overlay without Arena running: shows a made-up draft pack or game, different on every start.

demo.py draft [SET]     pack 1, pick 1
demo.py picks [SET]     the deck builder after a draft: your picks and the win rates of decks
demo.py sealed [SET]    the deck builder in a sealed event: your pool, rated the same way
demo.py game [SET [CARD]]  a game in which the opponent has mana open, and the permanent CARD if given
demo.py game SET UUUU      the opponent has exactly these lands untapped (letters of WUBRG)

Arena must be installed, its card database is used. SET is a set code like TDM,
or part of a cube's name like powered.
"""

import ctypes
import json
import os
import random
import re
import signal
import sys
import tempfile

from sidekick import window
from sidekick.cards import CREATURE, CardDB
from sidekick.downloads import load_cubes
from sidekick.mana import COLORS, parse_cost

BASICS = dict(zip(COLORS, ("Plains", "Island", "Swamp", "Mountain", "Forest")))
ADD_MANA = dict(zip(COLORS, range(1001, 1006)))  # ability ids of the basics' "{T}: Add ..."
MANA = {"W": "White", "U": "Blue", "B": "Black", "R": "Red", "G": "Green", "C": "Colorless"}
ME, OPPONENT = 1, 2
IN_DECK_BUILDER = '{"fromSceneName":"EventLanding","toSceneName":"DeckBuilder"}'


def pool(db, code):
    """The cards of a set, or of the first cube with code in its name."""
    return db.pool(code) or db.named(next((c for name, c in load_cubes().items() if code.lower() in name.lower()), []))


def draft(db, code):
    """Log lines that offer the first pack of a draft."""
    grps = list({c.grp for c in pool(db, code).values()})
    pack = random.sample(grps, min(14, len(grps)))
    return [f'Draft.Notify {{"SelfPick":1,"SelfPack":1,"PackCards":"{",".join(map(str, pack))}"}}']


def picks(db, code):
    """Log lines of a finished draft: the deck builder, with picks mostly in two colors."""
    cards = list(pool(db, code).values())
    colors = set(random.sample(COLORS, 2))
    fits = [c.grp for c in cards if c.colors <= colors]
    picked = random.sample(fits, min(36, len(fits))) + random.sample([c.grp for c in cards], 6)
    return [
        *draft(db, code),  # loads the set's win rates
        json.dumps({"PickedCards": list(map(str, picked))}),  # like a bot draft: all picks so far
        "[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {}",
        IN_DECK_BUILDER,
    ]


def sealed(db, code):
    """The log line that lists your events, with a sealed pool of six packs in it."""
    grps = [c.grp for c in pool(db, code).values()]
    cards = random.sample(grps, min(84, len(grps)))
    course = {"InternalEventName": f"Sealed_{code}_20260101", "CurrentModule": "DeckSelect", "CardPool": cards}
    return [json.dumps({"Courses": [course]}), IN_DECK_BUILDER]


def mana_cost(text):
    generic, pips = parse_cost(text)
    cost = [{"color": [f"ManaColor_{MANA[c]}" for c in sorted(pip)], "count": 1} for pip in pips]
    return cost + ([{"color": ["ManaColor_Generic"], "count": generic}] if generic else [])


def abilities(db, grp):
    ids = db.query("select AbilityIds from Cards where GrpId=?", (grp,))[0][0]
    return [int(a.split(":")[0]) for a in ids.split(",") if a]


def activated(db, grp):
    """(kind of action, id, mana cost) of a permanent's activated abilities."""
    for aid in abilities(db, grp):
        head, colon, effect = db.ability(aid)[0].partition(":")
        if head.startswith("{o") and colon and "this card" not in head:
            kind = "Activate_Mana" if "Add " in effect else "Activate"
            yield kind, aid, db.query("select OldSchoolManaText from Abilities where Id=?", (aid,))[0][0] or ""


def game(db, code, permanent=None):
    """Log lines of a running game in which the opponent has at least one untapped land.
    permanent: name of a card the opponent controls, with 7 untapped lands to make use of it,
    or the opponent's untapped lands as WUBRG letters, like UUUU."""
    mana = permanent if permanent and re.fullmatch("[WUBRG]+", permanent) else None
    permanent = None if mana else permanent
    cards = list(pool(db, code).values())
    chosen = [c for c in cards if c.name == permanent]
    if permanent and not chosen:
        sys.exit(f"{code} has no card {permanent}")
    basics = {}
    for color, name in BASICS.items():
        rows = db.query("select GrpId from Cards join Localizations_enUS on LocId=TitleId where Loc=? limit 1", (name,))
        if rows:
            basics[color] = rows[0][0]
    objects, actions, zones = [], [], {}

    def add(zone, owner, grp=None, **more):
        """Put a card in a zone; without a grp it is face down."""
        iid = 100 + sum(map(len, zones.values()))
        zones.setdefault((zone, owner), []).append(iid)
        if grp:
            objects.append(
                {
                    "instanceId": iid,
                    "grpId": grp,
                    "type": "GameObjectType_Card",
                    "ownerSeatId": owner,
                    "zoneId": zone + 10 * owner,
                    **more,
                }
            )
        return iid

    def act(iid, kind, ability, cost=()):
        actions.append(
            {
                "seatId": OPPONENT,
                "action": {
                    "instanceId": iid,
                    "actionType": f"ActionType_{kind}",
                    "abilityGrpId": ability,
                    "manaCost": list(cost),
                },
            }
        )

    def playable(colors):
        return [c for c in cards if c.colors <= set(colors)]

    battlefield, hand, library = 1, 2, 3

    colors = random.sample(list(basics), min(2, len(basics)))
    lands = random.randint(2, 7)
    untapped = random.randint(1, lands)
    if chosen:
        colors = sorted(chosen[0].colors & set(basics)) or colors
        lands = untapped = 7
    if mana:
        colors, lands = list(mana), len(mana)
        untapped = lands
    for n in range(lands):
        color = colors[n % len(colors)]
        iid = add(battlefield, OPPONENT, basics[color], isTapped=n >= untapped)
        if n < untapped:
            act(iid, "Activate_Mana", ADD_MANA[color])
    creatures = [c for c in playable(colors) if CREATURE in c.types and c not in chosen]
    for card in chosen + random.sample(creatures, min(random.randint(1, 3), len(creatures))):
        iid = add(
            battlefield,
            OPPONENT,
            card.grp,
            cardTypes=["CardType_Creature"] if CREATURE in card.types else [],
            uniqueAbilities=[{"grpId": a} for a in abilities(db, card.grp)],
        )
        for kind, ability, cost in activated(db, card.grp):
            act(iid, kind, ability, mana_cost(cost))
    for _ in range(random.randint(1, 7)):
        add(hand, OPPONENT)

    colors = random.sample(list(basics), min(2, len(basics)))
    deck = [c.grp for c in random.choices(playable(colors), k=23)]
    deck += [basics[colors[n % len(colors)]] for n in range(17)]
    random.shuffle(deck)
    for grp in deck[:7]:
        add(hand, ME, grp)
    for _ in deck[7:]:
        add(library, ME)

    names = {battlefield: "Battlefield", hand: "Hand", library: "Library"}
    state = {
        "type": "GameStateType_Full",
        "gameObjects": objects,
        "actions": actions,
        "zones": [
            {
                "zoneId": zone + 10 * owner,
                "type": f"ZoneType_{names[zone]}",
                "ownerSeatId": owner,
                "objectInstanceIds": ids,
            }
            for (zone, owner), ids in zones.items()
        ],
    }
    messages = [
        {"type": "GREMessageType_ConnectResp", "systemSeatIds": [ME], "deckCards": deck},
        {"type": "GREMessageType_GameStateMessage", "gameStateMessage": state},
    ]
    return [
        f'matchGameRoomStateChangedEvent {{"eventId": "PremierDraft_{code}_20260101"}}',
        json.dumps({"greToClientEvent": {"greToClientMessages": messages}}),
    ]


SCENARIOS = {"draft": draft, "picks": picks, "sealed": sealed, "game": game}


def main(scenario, code="TDM", *card):
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # tkinter would swallow Ctrl+C
    db = CardDB(window.LOG)
    if not pool(db, code):
        sys.exit(f"No set or cube {code}")
    with open(window.LOG, encoding="utf-8", errors="replace") as f:
        install = next(line for line in f if "Mono path[0]" in line)
    with tempfile.TemporaryDirectory() as folder:
        window.LOG = os.path.join(folder, "Player.log")
        with open(window.LOG, "w", encoding="utf-8") as f:
            f.write("\n".join([install.strip(), *SCENARIOS[scenario](db, code, *card)]) + "\n")
        # Pretend Arena is the active window and no other overlay is running.
        ctypes.windll.user32.FindWindowW = lambda *_: 1
        ctypes.windll.user32.GetForegroundWindow = lambda: 1
        ctypes.windll.kernel32.GetLastError = lambda: 0
        window.run_overlay()


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 4 or sys.argv[1] not in SCENARIOS:
        sys.exit(__doc__)
    main(sys.argv[1], *map(str.upper, sys.argv[2:3]), *sys.argv[3:])
