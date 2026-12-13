from sidekick.cards import Card, hand_abilities


def test_abilities_used_by_discarding_the_card():
    shrink = "{o2oB}, Discard this card: Target creature gets -4/-4 until end of turn."
    assert hand_abilities({1: "Flying", 2: shrink}) == {2: shrink}
    assert hand_abilities({1: "Basic landcycling {o2}"}) == {}  # only fetches a land
    assert hand_abilities({1: "Cycling {o2}", 2: "When you cycle CARDNAME, draw a card."}) == {
        1: "Cycling {o2}. When you cycle CARDNAME, draw a card."}
    assert hand_abilities({1: "{oT}, Discard a card: Draw a card."}) == {}


def test_card(db):
    assert db.card(101) == Card(101, "Bolt", ["4"], {"R"}, (0, [{"R"}]), True, 0, [], [], ["R"])
    assert db.card(102).instant  # flash
    assert not db.card(104).instant
    assert db.card(108).discount == 3
    assert db.card(999) is None


def test_set_of(db):
    assert db.set_of([101, 102, 109]) == "TST"
    assert db.set_of([999]) is None


def test_pool(db):
    pool = db.pool("TST")
    assert set(pool) == {"Bolt", "Ambusher", "Ogre", "Cycler", "Giant", "Stomp", "Bargain", "Pinger"}  # no plain lands
    assert pool["Stomp"].grp == 106  # an Adventure shows the whole card's image
