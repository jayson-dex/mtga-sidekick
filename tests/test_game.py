import json
from types import SimpleNamespace

from sidekick.cards import Card
from sidekick.game import Game, parse_deck, parse_pack, parse_picks, parse_pool
from sidekick.render import render_deck

PING = "Pinger (battlefield): {T}: Pinger deals 1 damage to any target."
CYCLE = "{1}{R}, Discard this card: Draw two cards."


def test_parse_pack():
    # In the format other open-source trackers test against.
    human = (
        '[UnityCrossThreadLogger]Draft.Notify {"draftId":"x","SelfPick":2,"SelfPack":1,"PackCards":"90701,90416,90606"}'
    )
    bot = (
        r'{"CurrentModule":"BotDraft","Payload":"{\"DraftStatus\":\"PickNext\",\"PackNumber\":0,\"PickNumber\":1,'
        r'\"NumCardsToPick\":1,\"DraftPack\":[\"106237\",\"106252\"],\"PickedCards\":[\"106259\"]}"}'
    )
    assert parse_pack(human) == (1, 2, [90701, 90416, 90606])
    assert parse_pack(bot) == (1, 2, [106237, 106252])
    assert parse_pack('{"DraftPack":[]}') is None


def made(pick, *grps, draft="x"):
    """The log line for a pick in a draft with other players, in the format that 17Lands' tracker reads."""
    request = f'{{"DraftId":"{draft}","GrpIds":{list(grps)},"Pack":1,"Pick":{pick}}}'.replace('"', r"\"")
    return f'[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {{"id":"1-2","request":"{request}"}}'


def test_parse_picks():
    assert parse_picks(made(2, 90701)) == ("x", {(1, 2): [90701]})
    assert parse_picks(made(2, 90701, 90416)) == ("x", {(1, 2): [90701, 90416]})  # some events take two at a time
    bot = r'{"Payload":"{\"PackNumber\":0,\"PickNumber\":2,\"DraftPack\":[\"5\"],\"PickedCards\":[\"7\",\"8\"]}"}'
    assert parse_picks(bot) == (None, {(0, 0): [7, 8]})
    assert parse_picks(bot.replace(r"\"7\",\"8\"", "")) == (None, {(0, 0): []})
    assert parse_picks("[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {}") is None
    assert parse_picks('{"GrpIds":[1]}') is None


def test_picks_start_over_with_a_new_draft(game):
    def feed(line):
        list(game.feed(line))
        return [grp for grps in game.picks.values() for grp in grps]

    def offer(draft, pick):
        return f'Draft.Notify {{"draftId":"{draft}","SelfPick":{pick},"SelfPack":1,"PackCards":"101,104"}}'

    assert feed(made(1, 101)) == [101]  # the first pack isn't always in the log
    assert feed(offer("x", 2)) == [101]
    assert feed(made(2, 104)) == feed(made(2, 104)) == [101, 104]  # sent twice
    assert feed(offer("y", 1)) == []
    assert feed(made(1, 106, draft="y")) == [106]
    assert feed('{"DraftPack":["101"],"PackNumber":0,"PickNumber":2,"PickedCards":["104","105"]}') == [104, 105]
    assert feed(offer("z", 1)) == []


def test_pair(game, monkeypatch):
    def pair(*picks):
        game.picks = dict(enumerate([n] for n in range(len(picks))))
        monkeypatch.setattr(game, "db", SimpleNamespace(card=lambda n: picks[n] and SimpleNamespace(colors=picks[n])))
        return game.pair()

    W, U, B, G = map(set, "WUBG")
    assert pair() is None
    assert pair(W, W, W, U, U) is None  # too early
    assert pair(W, W, W, U, U, U) == "WU"
    assert pair(W, W, W, U, U, W | U) == "WU"
    assert pair(*[W] * 8) is None  # one color fits four pairs
    assert pair(*[W] * 4, *[B] * 2, *[U] * 3) is None  # close
    assert pair(*[W] * 4, *[U] * 3, B, G) == "WU"
    assert pair(*[W] * 4, *[U] * 3, *[B] * 2) == "WU"  # stays with a smaller lead
    assert pair(*[W] * 4, *[U] * 3, *[B] * 3) is None  # until another pair fits as many
    assert pair(*[W] * 4, *[U] * 3, *[B] * 4) is None
    assert pair(*[W] * 4, *[U] * 3, *[B] * 5) is None  # WB leads, but UB is close
    assert pair(*[W] * 4, *[U] * 3, *[B] * 5, W) == "WB"
    assert pair(*[W] * 3, *[U] * 2, set(), None) is None  # colorless or unknown
    game.chosen = "UB"  # by the user
    assert pair() == pair(*[W] * 4, *[U] * 3, *[B] * 5, W) == "UB"
    assert game.guess_pair() == "WB"


def test_chosen_pair_lasts_one_draft(game):
    def offer(pack, pick, draft=""):
        draft = f'"draftId":"{draft}",' if draft else ""
        list(game.feed(f'Draft.Notify {{{draft}"SelfPick":{pick},"SelfPack":{pack},"PackCards":"101"}}'))
        return game.chosen

    offer(1, 2, "x")
    game.chosen = "UB"
    list(game.feed(made(2, 101)))
    assert offer(1, 3, "x") == offer(2, 1, "x") == "UB"
    assert offer(1, 2, "y") is None  # a new draft
    game.chosen = "UB"
    list(game.feed(made(3, 101, draft="z")))  # its first pack didn't show
    assert game.chosen is None
    game.chosen = "UB"
    assert offer(2, 5) == "UB"  # bot drafts have no id
    assert offer(1, 1) is None


def test_parse_deck():
    # At game start, and as submitted after sideboarding
    assert parse_deck('{"connectResp":{"deckMessage":{"deckCards":[3,1,2,1],"sideboardCards":[9]}}}') == [3, 1, 2, 1]
    assert parse_deck('{"submitDeckResp": {"deck": {"deckCards": [ 1, 2 ]}}}') == [1, 2]
    assert parse_deck('{"deckCards":[]}') is None


def test_cards_left_in_library():
    cards = {
        g: Card(g, name, types, set(), cost, False, 0, [], faces)
        for g, name, types, cost, faces in (
            (1, "Island", ["5"], (0, []), []),
            (2, "Island", ["5"], (0, []), []),
            (3, "Bear", ["2"], (1, [{"G"}]), []),
            (4, "Day", ["2"], (2, []), [5]),
            (5, "Night", ["2"], (0, []), [4]),
        )
    }
    game = Game(SimpleNamespace(card=cards.get))
    game.me, game.deck = 1, [1, 2, 3, 3, 4, 99]  # 99: unknown card

    def play(full=False, **zones):
        """zones: name=[(instance, card, owner, object type)]"""
        game.apply(
            {
                "type": "GameStateType_Full" if full else "GameStateType_Diff",
                "zones": [
                    {"zoneId": n, "type": f"ZoneType_{n}", "ownerSeatId": 1, "objectInstanceIds": [o[0] for o in objs]}
                    for n, objs in zones.items()
                ],
                "gameObjects": [
                    {"instanceId": i, "grpId": g, "ownerSeatId": s, "type": f"GameObjectType_{t}"}
                    for n, objs in zones.items()
                    for i, g, s, t in objs
                    if g
                ],
            }
        )
        lines = [t if isinstance(t, str) else f"{t.lead:>2} {t.name}" for t, _ in render_deck(game)]
        return [line for line in lines if line and not line.startswith("Next draw")]

    library = [(i, None, 1, "") for i in range(10, 15)]
    assert play(True, Library=library) == ["Left in your deck (5)", " 2 Bear", " 1 Day", " 2 Island"]
    # Drawing the Bear and the other Island's art
    assert play(Library=library[2:], Hand=[(20, 3, 1, "Card"), (21, 2, 1, "Card")]) == [
        "Left in your deck (3)",
        " 1 Bear",
        " 1 Day",
        " 1 Island",
    ]
    # The Bear is cast under a new id: counted once. Tokens, the opponent's and sideboard cards don't count.
    assert play(
        Hand=[(21, 2, 1, "Card")],
        Limbo=[(20, 3, 1, "Card")],
        Sideboard=[(40, 4, 1, "Card")],
        Battlefield=[(22, 3, 1, "Card"), (30, 3, 1, "Token"), (31, 1, 2, "Card")],
    )[1:] == [" 1 Bear", " 1 Day", " 1 Island"]
    # Transformed: the last Day is gone. Shuffled back, the Bear returns.
    assert play(Battlefield=[(23, 5, 1, "Card")])[1:] == [" 2 Bear", " 1 Island"]


def test_opponents_plays(opponent):
    # Equip is sorcery speed, Ambusher needs green, Bargain only fits with its discount
    assert opponent() == (2, [PING], ["Bargain if discounted", "Bolt", f"Cycler {CYCLE}", "Stomp"])
    assert opponent(tapped=1) == (1, [PING], ["Bolt"])
    assert opponent(tapped=2) == (0, [PING], [])


def test_last_cards_of_a_pack_do_not_change_the_set(game):
    def offer(*grps):
        list(game.feed(f'Draft.Notify {{"SelfPick":1,"SelfPack":1,"PackCards":"{",".join(map(str, grps))}"}}'))
        return game.stats.set_code

    assert offer(*[101] * 12, 201) == "TST"
    assert offer(201) == "TST"  # only a bonus sheet card is left
    assert offer(*[201, 202] * 4) == "ARC"  # another draft


def test_bonus_sheet_arrives_during_the_game(game, opponent):
    assert "Archive Bolt" not in opponent()[2]
    game.bonus.cards = ["ARC:201"]
    assert "Archive Bolt" in opponent()[2]


def test_opponents_creature_that_cannot_tap(opponent):
    assert opponent(pinger={"isTapped": True})[1] == []
    assert opponent(pinger={"hasSummoningSickness": True})[1] == []
    assert opponent(pinger={"hasSummoningSickness": True, "uniqueAbilities": [{"grpId": 9}]})[1] == [PING]  # haste


def test_opponents_revealed_hand(opponent):
    # Revealed cards are certain; with no hidden card left there is nothing to guess
    assert opponent(revealed=[101, 105, 104], hand=3)[1:] == ([PING, "Bolt (in hand)", f"Cycler (hand): {CYCLE}"], [])
    assert opponent(hand=0)[2] == []


def test_opponent_casts_only_instants_from_exile(opponent):
    assert opponent(exile=[101, 104], extra=[(50, "Cast", 0, 1), (51, "Cast", 0, 1)])[1] == [PING, "Bolt (exile): cast"]


def test_opponents_permanent_gives_flash(opponent):
    usual = opponent()[2]
    first_creature = {"uniqueAbilities": [{"grpId": 70}]}  # and costs {2} less
    with_creatures = sorted([*usual, "Giant", "Ogre", "Pinger"])
    assert opponent(pinger=first_creature)[2] == with_creatures  # Cycler still costs too much
    assert opponent(pinger=first_creature, stack=[101])[2] == with_creatures  # not a creature spell
    assert opponent(pinger={**first_creature, "controllerSeatId": 1})[2] == usual
    # sorceries, also as half of a card, and Giants
    by_kind = {"uniqueAbilities": [{"grpId": 71}]}
    assert opponent(pinger=by_kind)[2] == sorted([*usual, "Roast"])
    assert opponent(
        lands=3, pinger=by_kind, revealed=[106, 104], exile=[106, 104], extra=[(50, "Cast", 0, 1), (51, "Cast", 0, 1)]
    )[1] == [PING, "Giant (exile): cast", "Giant (in hand)"]


def test_only_the_first_creature_each_turn_has_flash(game):
    def creatures(turn, **stack):
        """After a log line that has only what changed."""
        game.apply(
            {
                "turnInfo": {"turnNumber": turn},
                "gameObjects": [
                    {"instanceId": 60, "grpId": 104, "ownerSeatId": 2, "type": "GameObjectType_Card", **stack}
                ],
            }
        )
        return game.flash_grants()

    game.me = 1
    game.apply(
        {
            "type": "GameStateType_Full",
            "turnInfo": {"turnNumber": 1},
            "gameObjects": [
                {"instanceId": 30, "grpId": 110, "zoneId": 1, "ownerSeatId": 2, "uniqueAbilities": [{"grpId": 70}]}
            ],
            "zones": [{"zoneId": 1, "type": "ZoneType_Battlefield"}, {"zoneId": 4, "type": "ZoneType_Stack"}],
        }
    )
    assert creatures(1, zoneId=4, ownerSeatId=1) == [(["creature"], 2)]  # yours
    assert creatures(1, zoneId=4) == []
    assert creatures(1, zoneId=1) == []  # resolved
    assert creatures(2, zoneId=1) == [(["creature"], 2)]


def test_land_cannot_pay_for_its_own_tap_ability(opponent):
    draw = [(20, "Activate", 63, 2)]
    assert len(opponent(lands=2, extra=draw)[1]) == 1
    assert len(opponent(lands=3, extra=draw)[1]) == 2


def test_opponents_mana_from_nonlands(opponent):
    def mana(ability, **permanent):
        """One Mountain, and the Pinger's permanent with a mana ability."""
        return opponent(lands=1, pinger=permanent, extra=[(30, "Activate_Mana", ability, 0)])

    treasure = {"cardTypes": ["CardType_Artifact"], "hasSummoningSickness": True}  # only matters for creatures
    count, _, maybe = mana(64, **treasure)
    assert count == 2 and "Ambusher" in maybe  # needs green, which only the Treasure makes
    assert mana(64, **treasure, isTapped=True)[0] == 1
    assert mana(62)[0] == 2
    assert mana(62, hasSummoningSickness=True)[0] == 1
    assert mana(62, isTapped=True)[0] == 1


def test_ignore_any_color_mana(game, opponent):
    def guesses(ability=64, **state):
        """With a Treasure, or another permanent that has this mana ability."""
        treasure = {"cardTypes": ["CardType_Artifact"]}
        opponent(pinger=treasure, extra=[(30, "Activate_Mana", ability, 0)], **state)
        return [c.name for c, *_ in game.view(ignore_any=True)["maybe"]]

    assert guesses(lands=1) == ["Bargain", "Bolt", "Cycler", "Stomp"]  # the Treasure still pays, but not for green
    assert "Ambusher" in [c.name for c, *_ in game.view()["maybe"]]
    assert len(game.view(ignore_any=True)["mana"][1]) == 5  # the open mana shown stays the same
    assert guesses(lands=1, tapped=1) == ["Bolt"]  # a tapped Mountain still tells the color
    assert "Bolt" in guesses(lands=0)  # no land to tell the colors: any color counts
    opponent(lands=1, revealed=[102], pinger={"cardTypes": []}, extra=[(30, "Activate_Mana", 64, 0)])
    assert "Ambusher (in hand)" in [t for t, _ in game.view(ignore_any=True)["sure"]]  # known cards are no guess


def test_game_over(game, opponent):
    opponent()
    assert game.active()
    opponent(stage="GameStage_GameOver")
    assert not game.active()


def test_cube(game, opponent):
    list(game.feed('Draft.Notify {"SelfPick":1,"SelfPack":1,"PackCards":"101,201,203,205,206,109,110,104"}'))
    cube = game.stats
    assert cube is game.cube and "Archive Bolt" in cube.names
    opponent()
    list(game.feed('matchGameRoomStateChangedEvent {"eventId": "CubeDraft_20260101"}'))
    list(game.feed('{"deckCards":[101,201,103,103]}'))
    assert game.cube is cube  # loaded once for the draft and its games
    assert game.view()["maybe"] == []
    cube.cards = ["Archive Bolt", "Ambusher"]
    assert [c.name for c, *_ in game.view()["maybe"]] == ["Archive Bolt"]
    list(game.feed(f'{{"deckCards":{[101] * 60}}}'))  # then a constructed game
    assert game.cube is None and game.view()["maybe"] == []
    list(game.feed('matchGameRoomStateChangedEvent {"eventId": "PremierDraft_TST_20260101"}'))
    list(game.feed('{"deckCards":[101,103]}'))
    assert game.cube is None and "Bolt" in [c.name for c, *_ in game.view()["maybe"]]


def courses(*courses):
    """The log line listing your events, in the shape Arena logs it."""
    return json.dumps({"Courses": [{"CardPool": [], **c} for c in courses]})


def test_parse_pool():
    sealed = {"InternalEventName": "Sealed_TST_20260101", "CurrentModule": "DeckSelect", "CardPool": [101, 104]}
    draft = {"InternalEventName": "QuickDraft_TST_20260101", "CurrentModule": "CreateMatch", "CardPool": [106]}
    assert parse_pool(courses({"InternalEventName": "Ladder"}, sealed, draft)) == [106]
    assert parse_pool(courses({"InternalEventName": "Ladder"}, sealed)) == [101, 104]
    assert parse_pool(courses({"InternalEventName": "Ladder"})) is None  # constructed: no pool
    assert parse_pool(courses({**sealed, "CurrentModule": "Complete"})) is None
    assert parse_pool(json.dumps({"Course": sealed})) == [101, 104]  # one event, as when you join it
    assert parse_pool('"CardPool":[1 not json') is None


def test_pool_from_the_events(game):
    sealed = {"InternalEventName": "Sealed_TST_20260101", "CurrentModule": "DeckSelect", "CardPool": [101, 104, 106]}
    game.chosen = "BR"
    list(game.feed(courses(sealed)))
    assert game.picks == {(0, 0): [101, 104, 106]} and game.stats.set_code == "TST" and game.chosen is None
    game.chosen = "BR"
    list(game.feed(courses({**sealed, "CardPool": [106, 101, 104]})))  # the same cards again: keeps your pair
    assert game.chosen == "BR"
    game.drafting = True
    list(game.feed(courses({**sealed, "CardPool": [101]})))  # during a draft its own picks count
    assert game.picks == {(0, 0): [101, 104, 106]}
