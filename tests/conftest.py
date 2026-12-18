"""Shared fixtures: a small copy of Arena's card database and a game fed with log lines."""

import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

import sidekick.game
from sidekick.cards import CardDB
from sidekick.game import Game

CARDS = [  # id, name, types, colors, cost, abilities, primary, linked face type, linked faces, set
    (101, "Bolt", "4", "4", "oR", "", 1, 0, "", "TST"),
    (102, "Ambusher", "2", "5", "o1oG", "7:0", 1, 0, "", "TST"),
    (103, "Mountain", "5", "", "", "62:0", 1, 0, "", "TST"),
    (104, "Ogre", "2", "4", "o2oR", "", 1, 0, "", "TST"),
    (105, "Cycler", "2", "4", "o4oR", "50:0", 1, 0, "", "TST"),
    (106, "Giant", "2", "4", "o2oR", "", 1, 0, "107", "TST"),
    (107, "Stomp", "4", "4", "o1oR", "", 0, 7, "106", "TST"),
    (108, "Bargain", "4", "4", "o4oR", "51:0", 1, 0, "", "TST"),
    (109, "Bolt", "4", "4", "oR", "", 1, 0, "", "OLD"),
    (110, "Pinger", "2", "4", "o2oR", "60:0,61:0", 1, 0, "", "TST"),
    (111, "Roast", "10", "4", "oR", "", 0, 17, "104", "TST"),
    (201, "Archive Bolt", "4", "4", "oR", "", 1, 0, "", "ARC"),
    (202, "Archive Shock", "4", "4", "oR", "", 1, 0, "", "ARC"),
    (203, "Guest", "2", "4", "o6oR", "", 1, 0, "", "SPG"),
    (204, "Alchemist", "2", "4", "o6oR", "", 1, 0, "", "Y26"),
    (205, "Source", "4", "4", "oR", "", 1, 0, "", "SRC"),
    (206, "Old Guest", "4", "4", "oR", "", 1, 0, "", "SPG"),
]
RELEASES = {203: "SPG-TST", 204: "Y26-TST", 206: "SPG-OLD"}
ORDER = {104: 1, 110: 0}  # rarity: 0 mythic, 3 common
UNNUMBERED = (203, 205, 206)
TYPES = {"2": "Creature", "4": "Instant", "5": "Basic Land", "10": "Sorcery"}
SUBTYPES = {104: "Ogre Warrior", 106: "Giant"}
ABILITIES = [  # id, text, cost
    (7, "Flash", ""),
    (50, "{o1oR}, Discard this card: Draw two cards.", "o1oR"),
    (51, "This spell costs {o3} less to cast if you control a Giant.", ""),
    (60, "{oT}: CARDNAME deals 1 damage to any target.", ""),
    (61, "Equip {o1}", "o1"),
    (62, "{oT}: Add {oR}.", ""),
    (63, "{oRoR}, {oT}: Draw a card.", "oRoR"),
    (64, "{oT}, Sacrifice this artifact: Add one mana of any color.", ""),
    (
        70,
        "The first creature spell you cast each turn costs {o2} less to cast and can be cast as though it had flash.",
        "",
    ),
    (71, "You may cast sorcery spells and Giant spells as though they had flash.", ""),
]


@pytest.fixture(scope="session")
def db(tmp_path_factory):
    arena = tmp_path_factory.mktemp("arena")
    raw = arena / "Downloads" / "Raw"
    raw.mkdir(parents=True)
    with closing(sqlite3.connect(raw / "Raw_CardDatabase_1.mtga")) as con, con:
        con.execute(
            "create table Cards (GrpId, TitleId, Types, Colors, OldSchoolManaText, AbilityIds, IsPrimaryCard,"
            " LinkedFaceType, LinkedFaceGrpIds, ExpansionCode, TypeTextId, SubtypeTextId, CollectorNumber,"
            " DigitalReleaseSet, IsToken, Order_MythicToCommon, Order_LandLast, Order_ColorOrder)"
        )
        con.execute("create table Abilities (Id, TextId, OldSchoolManaText, LoyaltyCost)")
        con.execute("create table Localizations_enUS (LocId, Formatted, Loc)")
        con.executemany(
            "insert into Cards values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)",
            [
                (
                    c[0],
                    c[0],
                    *c[2:],
                    2000 + c[0],
                    3000 + c[0],
                    "0" if c[0] in UNNUMBERED else str(c[0]),
                    RELEASES.get(c[0], ""),
                    *((ORDER.get(c[0], 3), int(c[2] == "5"), int(c[3] or 5) - 1) if c[6] else (None,) * 3),
                )
                for c in CARDS
            ],
        )
        con.executemany("insert into Abilities values (?,?,?,'')", [(i, 1000 + i, cost) for i, _, cost in ABILITIES])
        con.executemany(
            "insert into Localizations_enUS values (?,1,?)",
            [c[:2] for c in CARDS]
            + [(1000 + i, f"<b>{text}</b>") for i, text, _ in ABILITIES]
            + [(2000 + c[0], TYPES[c[2]]) for c in CARDS]
            + [(3000 + i, s) for i, s in SUBTYPES.items()],
        )
    log = arena / "Player.log"
    log.write_text(f"Mono path[0] = '{arena}/Managed'\n", encoding="utf-8")
    return CardDB(log)


@pytest.fixture
def game(db, monkeypatch):
    monkeypatch.setattr(
        sidekick.game,
        "Stats",
        lambda code: SimpleNamespace(
            set_code=code, rates={"Bolt": 60.04, "Giant": 61.5}, note="", rates_in=lambda colors: None, decks={}
        ),
    )  # the real one downloads
    monkeypatch.setattr(sidekick.game, "Bonus", lambda code: SimpleNamespace(set_code=code, cards=[]))
    monkeypatch.setattr(
        sidekick.game,
        "Cube",
        lambda names: SimpleNamespace(
            names=names, cards=[], rates={}, decks={}, note="", status="Loading...", fits=lambda names: True
        ),
    )
    return Game(db)


@pytest.fixture
def opponent(game):
    """Puts the game in a state where the opponent (seat 2) has Mountains and a Pinger. -> (mana, sure, maybe)"""
    list(game.feed('matchGameRoomStateChangedEvent {"eventId": "PremierDraft_TST_20260101"}'))

    def state(lands=2, tapped=0, pinger=None, revealed=(), hand=2, exile=(), extra=(), stage="", stack=(), turn=1):
        """extra: actions as (instance, kind, ability, red mana cost); exiled cards are instances 50, 51..., the stack 60, 61..."""
        objs = [{"instanceId": 20 + n, "grpId": 103, "zoneId": 1, "isTapped": n < tapped} for n in range(lands)]
        objs.append({"instanceId": 30, "grpId": 110, "zoneId": 1, "cardTypes": ["CardType_Creature"], **(pinger or {})})
        objs += [{"instanceId": 40 + n, "grpId": g, "zoneId": 2} for n, g in enumerate(revealed)]
        objs += [{"instanceId": 50 + n, "grpId": g, "zoneId": 3} for n, g in enumerate(exile)]
        objs += [
            {"instanceId": 60 + n, "grpId": g, "zoneId": 4, "type": "GameObjectType_Card"} for n, g in enumerate(stack)
        ]
        actions = [(20 + n, "Activate_Mana", 62, 0) for n in range(lands)]
        actions += [(30, "Activate", 60, 0), (30, "Activate", 61, 0), *extra]
        message = {
            "type": "GameStateType_Full",
            "gameObjects": [{**o, "ownerSeatId": 2} for o in objs],
            "zones": [
                {"zoneId": 1, "type": "ZoneType_Battlefield"},
                {"zoneId": 3, "type": "ZoneType_Exile"},
                {"zoneId": 4, "type": "ZoneType_Stack"},
                {
                    "zoneId": 2,
                    "type": "ZoneType_Hand",
                    "ownerSeatId": 2,
                    "objectInstanceIds": list(range(40, 40 + hand)),
                },
            ],
            "actions": [
                {
                    "seatId": 2,
                    "action": {
                        "instanceId": i,
                        "actionType": f"ActionType_{kind}",
                        "abilityGrpId": ability,
                        "manaCost": [{"color": ["ManaColor_Red"], "count": red}] if red else [],
                    },
                }
                for i, kind, ability, red in actions
            ],
            "turnInfo": {"turnNumber": turn},
            "gameInfo": {"stage": stage},
        }
        list(
            game.feed(
                json.dumps(
                    {
                        "greToClientEvent": {
                            "greToClientMessages": [
                                {"type": "GREMessageType_ConnectResp", "systemSeatIds": [1]},
                                {"type": "GREMessageType_GameStateMessage", "gameStateMessage": message},
                            ]
                        }
                    }
                )
            )
        )
        v = game.view()
        return (
            len(v["mana"]),
            [t for t, _ in v["sure"]],
            [c.name + (f" {note}" if note else "") for c, note, *_ in v["maybe"]],
        )

    return state
