import gzip
import io

import overlay
from overlay import can_pay, hand_abilities, parse_cost, parse_pack, produced, win_rates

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

# 2 copies in a win, 1 in a loss -> 66.7%; B is below the sample limit.
overlay.MIN_SAMPLE = 3
dump = "won,opening_hand_A,drawn_A,opening_hand_B,drawn_B\nTrue,1,1,0,1\nFalse,0,1,0,0\n"
rates = win_rates(io.BytesIO(gzip.compress(dump.encode())))
assert list(rates) == ["A"] and round(rates["A"], 1) == 66.7
print("ok")
