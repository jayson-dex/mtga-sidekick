import gzip
import io
from types import SimpleNamespace

from sidekick import downloads
from sidekick.cards import Card, hand_abilities
from sidekick.downloads import newer, win_rates
from sidekick.game import Game, parse_deck, parse_pack
from sidekick.mana import can_pay, parse_cost, produced
from sidekick.render import render_deck

W, U, R, ANY = {"W"}, {"U"}, {"R"}, set("WUBRG")

assert parse_cost("o2oUoU") == (2, [U, U])
assert parse_cost("oXoR") == (0, [R])
assert parse_cost("o1o(W/U)") == (1, [{"W", "U"}])

assert can_pay((1, [U]), [U, W])
assert not can_pay((1, [U]), [U])           # too little mana
assert not can_pay((0, [U]), [W, W])        # wrong color
assert can_pay((0, [U, W]), [{"W", "U"}, U])  # dual must move over to W
assert not can_pay((0, [U, U]), [ANY, W])

assert produced("{oT}: Add {oU} or {oR}.") == [{"U", "R"}]
assert produced("{oT}: Add {oC}{oC}.") == [{"C"}, {"C"}]
assert produced("{oT}: Add one mana of any color.") == [ANY]

# Abilities used by discarding the card
shrink = "{o2oB}, Discard this card: Target creature gets -4/-4 until end of turn."
assert hand_abilities({1: "Flying", 2: shrink}) == {2: shrink}
assert hand_abilities({1: "Basic landcycling {o2}"}) == {}  # only fetches a land
assert hand_abilities({1: "Cycling {o2}", 2: "When you cycle CARDNAME, draw a card."}) == {
    1: "Cycling {o2}. When you cycle CARDNAME, draw a card."}
assert hand_abilities({1: "{oT}, Discard a card: Draw a card."}) == {}

# Draft messages, in the format other open-source trackers test against.
human = ('[UnityCrossThreadLogger]Draft.Notify {"draftId":"x","SelfPick":2,"SelfPack":1,'
         '"PackCards":"90701,90416,90606"}')
bot = (r'{"CurrentModule":"BotDraft","Payload":"{\"DraftStatus\":\"PickNext\",\"PackNumber\":0,\"PickNumber\":1,'
       r'\"NumCardsToPick\":1,\"DraftPack\":[\"106237\",\"106252\"],\"PickedCards\":[\"106259\"]}"}')
assert parse_pack(human) == (1, 2, [90701, 90416, 90606])
assert parse_pack(bot) == (1, 2, [106237, 106252])
assert parse_pack('{"DraftPack":[]}') is None

# Deck: at game start, and as submitted after sideboarding
assert parse_deck('{"connectResp":{"deckMessage":{"deckCards":[3,1,2,1],"sideboardCards":[9]}}}') == [3, 1, 2, 1]
assert parse_deck('{"submitDeckResp": {"deck": {"deckCards": [ 1, 2 ]}}}') == [1, 2]
assert parse_deck('{"deckCards":[]}') is None

# Cards left in the library
cards = {g: Card(g, name, types, set(), cost, False, 0, [], faces) for g, name, types, cost, faces in (
    (1, "Island", ["5"], (0, []), []), (2, "Island", ["5"], (0, []), []), (3, "Bear", ["2"], (1, [{"G"}]), []),
    (4, "Day", ["2"], (2, []), [5]), (5, "Night", ["2"], (0, []), [4]))}
game = Game(SimpleNamespace(card=cards.get))
game.me, game.deck = 1, [1, 2, 3, 3, 4, 99]  # 99: unknown card


def play(full=False, **zones):
    """zones: name=[(instance, card, owner, object type)]"""
    game.apply({"type": "GameStateType_Full" if full else "GameStateType_Diff",
                "zones": [{"zoneId": n, "type": f"ZoneType_{n}", "ownerSeatId": 1, "objectInstanceIds": [o[0] for o in objs]}
                          for n, objs in zones.items()],
                "gameObjects": [{"instanceId": i, "grpId": g, "ownerSeatId": s, "type": f"GameObjectType_{t}"}
                                for n, objs in zones.items() for i, g, s, t in objs if g]})
    return [t for t, _ in render_deck(game)][1:]


library = [(i, None, 1, "") for i in range(10, 15)]
assert play(True, Library=library) == ["LEFT IN YOUR DECK (5)", " 2 Bear", " 1 Day", " 2 Island"]
# Drawing the Bear and the other Island's art
assert play(Library=library[2:], Hand=[(20, 3, 1, "Card"), (21, 2, 1, "Card")]) == [
    "LEFT IN YOUR DECK (3)", " 1 Bear", " 1 Day", " 1 Island"]
# The Bear is cast under a new id: counted once. Tokens, the opponent's and sideboard cards don't count.
assert play(Hand=[(21, 2, 1, "Card")], Limbo=[(20, 3, 1, "Card")], Sideboard=[(40, 4, 1, "Card")], Battlefield=[
    (22, 3, 1, "Card"), (30, 3, 1, "Token"), (31, 1, 2, "Card")])[1:] == [" 1 Bear", " 1 Day", " 1 Island"]
# Transformed: the last Day is gone. Shuffled back, the Bear returns.
assert play(Battlefield=[(23, 5, 1, "Card")])[1:] == [" 2 Bear", " 1 Island"]

# 2 copies in a win, 1 in a loss -> 66.7%; B is below the sample limit.
downloads.MIN_SAMPLE = 3
dump = "won,opening_hand_A,drawn_A,opening_hand_B,drawn_B\nTrue,1,1,0,1\nFalse,0,1,0,0\n"
rates = win_rates(io.BytesIO(gzip.compress(dump.encode())))
assert list(rates) == ["A"] and round(rates["A"], 1) == 66.7
assert newer("v0.0.10", "0.0.9") and newer("v0.1.0", "0.0.9") and not newer("v0.0.9", "0.0.9") and not newer("v0.0.9", "0.0.10")
print("ok")
