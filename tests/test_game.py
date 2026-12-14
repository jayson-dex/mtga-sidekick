from types import SimpleNamespace

from sidekick.cards import Card
from sidekick.game import Game, parse_deck, parse_pack
from sidekick.render import render_deck

PING = "Pinger (battlefield): {T}: Pinger deals 1 damage to any target."
CYCLE = "{1}{R}, Discard this card: Draw two cards."


def test_parse_pack():
    # In the format other open-source trackers test against.
    human = ('[UnityCrossThreadLogger]Draft.Notify {"draftId":"x","SelfPick":2,"SelfPack":1,'
             '"PackCards":"90701,90416,90606"}')
    bot = (r'{"CurrentModule":"BotDraft","Payload":"{\"DraftStatus\":\"PickNext\",\"PackNumber\":0,\"PickNumber\":1,'
           r'\"NumCardsToPick\":1,\"DraftPack\":[\"106237\",\"106252\"],\"PickedCards\":[\"106259\"]}"}')
    assert parse_pack(human) == (1, 2, [90701, 90416, 90606])
    assert parse_pack(bot) == (1, 2, [106237, 106252])
    assert parse_pack('{"DraftPack":[]}') is None


def test_parse_deck():
    # At game start, and as submitted after sideboarding
    assert parse_deck('{"connectResp":{"deckMessage":{"deckCards":[3,1,2,1],"sideboardCards":[9]}}}') == [3, 1, 2, 1]
    assert parse_deck('{"submitDeckResp": {"deck": {"deckCards": [ 1, 2 ]}}}') == [1, 2]
    assert parse_deck('{"deckCards":[]}') is None


def test_cards_left_in_library():
    cards = {g: Card(g, name, types, set(), cost, False, 0, [], faces) for g, name, types, cost, faces in (
        (1, "Island", ["5"], (0, []), []), (2, "Island", ["5"], (0, []), []), (3, "Bear", ["2"], (1, [{"G"}]), []),
        (4, "Day", ["2"], (2, []), [5]), (5, "Night", ["2"], (0, []), [4]))}
    game = Game(SimpleNamespace(card=cards.get))
    game.me, game.deck = 1, [1, 2, 3, 3, 4, 99]  # 99: unknown card

    def play(full=False, **zones):
        """zones: name=[(instance, card, owner, object type)]"""
        game.apply({"type": "GameStateType_Full" if full else "GameStateType_Diff",
                    "zones": [{"zoneId": n, "type": f"ZoneType_{n}", "ownerSeatId": 1,
                               "objectInstanceIds": [o[0] for o in objs]} for n, objs in zones.items()],
                    "gameObjects": [{"instanceId": i, "grpId": g, "ownerSeatId": s, "type": f"GameObjectType_{t}"}
                                    for n, objs in zones.items() for i, g, s, t in objs if g]})
        lines = [t if isinstance(t, str) else f"{t.lead:>2} {t.name}" for t, _ in render_deck(game)]
        return [line for line in lines if line and not line.startswith("Next draw")]

    library = [(i, None, 1, "") for i in range(10, 15)]
    assert play(True, Library=library) == ["Left in your deck (5)", " 2 Bear", " 1 Day", " 2 Island"]
    # Drawing the Bear and the other Island's art
    assert play(Library=library[2:], Hand=[(20, 3, 1, "Card"), (21, 2, 1, "Card")]) == [
        "Left in your deck (3)", " 1 Bear", " 1 Day", " 1 Island"]
    # The Bear is cast under a new id: counted once. Tokens, the opponent's and sideboard cards don't count.
    assert play(Hand=[(21, 2, 1, "Card")], Limbo=[(20, 3, 1, "Card")], Sideboard=[(40, 4, 1, "Card")], Battlefield=[
        (22, 3, 1, "Card"), (30, 3, 1, "Token"), (31, 1, 2, "Card")])[1:] == [" 1 Bear", " 1 Day", " 1 Island"]
    # Transformed: the last Day is gone. Shuffled back, the Bear returns.
    assert play(Battlefield=[(23, 5, 1, "Card")])[1:] == [" 2 Bear", " 1 Island"]


def test_opponents_plays(opponent):
    # Equip is sorcery speed, Ambusher needs green, Bargain only fits with its discount
    assert opponent() == (2, [PING], ["Bargain if discounted", "Bolt", f"Cycler {CYCLE}", "Stomp"])
    assert opponent(tapped=1) == (1, [PING], ["Bolt"])
    assert opponent(tapped=2) == (0, [PING], [])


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


def test_game_over(game, opponent):
    opponent()
    assert game.active()
    opponent(stage="GameStage_GameOver")
    assert not game.active()
