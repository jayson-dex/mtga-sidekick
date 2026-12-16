from sidekick.cards import Card, covers, flash_grant, hand_abilities


def test_abilities_used_by_discarding_the_card():
    shrink = "{o2oB}, Discard this card: Target creature gets -4/-4 until end of turn."
    assert hand_abilities({1: "Flying", 2: shrink}) == {2: shrink}
    assert hand_abilities({1: "Basic landcycling {o2}"}) == {}  # only fetches a land
    assert hand_abilities({1: "Cycling {o2}", 2: "When you cycle CARDNAME, draw a card."}) == {
        1: "Cycling {o2}. When you cycle CARDNAME, draw a card."
    }
    assert hand_abilities({1: "{oT}, Discard a card: Draw a card."}) == {}


def test_card(db):
    assert db.card(101) == Card(101, "Bolt", ["4"], {"R"}, (0, [{"R"}]), True, 0, [], [], ["R"], {"instant"})
    assert db.card(104).kinds == {"creature", "ogre", "warrior"}
    assert db.card(102).instant  # flash
    assert not db.card(104).instant
    assert db.card(108).discount == 3
    assert db.card(999) is None


def test_order_on_the_draft_screen(db):
    # Rarity first, then lands last, colors and ids; a card without an order (107) or an unknown one shifts no other.
    assert db.as_displayed([999, 103, 107, 106, 102, 101, 104, 101, 110]) == [
        110,
        104,
        101,
        101,
        106,
        102,
        103,
        999,
        107,
    ]


def test_set_of(db):
    assert db.set_of([101, 102, 109]) == "TST"
    assert db.set_of([999]) is None
    assert db.set_of([101, 109]) is None  # no set has most of them


def test_pool(db):
    pool = db.pool("TST")
    assert set(pool) == {
        "Bolt",
        "Ambusher",
        "Ogre",
        "Cycler",
        "Giant",
        "Stomp",
        "Bargain",
        "Pinger",
        "Roast",
        "Guest",
    }  # no plain lands
    assert pool["Stomp"].grp == 106  # an Adventure shows the whole card's image


def test_abilities_that_give_spells_flash():
    assert flash_grant(
        "The first creature spell you cast each turn costs {o2} less to cast and can be cast as though it had flash."
    ) == (["creature"], True, 2)
    assert flash_grant("You may cast spells as though they had flash.") == ([""], False, 0)
    assert flash_grant("You may cast sorcery spells and Dragon spells as though they had flash.") == (
        ["sorcery", "dragon"],
        False,
        0,
    )
    assert flash_grant("You may cast the first creature spell you cast each turn as though it had flash.") == (
        ["creature"],
        True,
        0,
    )
    for text in (
        "Flash",
        "When CARDNAME dies, you may cast Dinosaur spells this turn as though they had flash.",
        "You may cast CARDNAME as though it had flash if you pay {o2} more to cast it.",
    ):
        assert flash_grant(text) is None


def test_spells_covered_by_a_flash_ability(db):
    bolt, ogre, land = map(db.card, (101, 104, 103))
    assert covers([""], ogre) and not covers([""], land)
    assert covers(["noncreature"], bolt) and not covers(["noncreature"], ogre)
    assert covers(["sorcery", "ogre"], ogre) and not covers(["sorcery", "ogre"], bolt)
    assert covers(["ogre creature"], ogre) and not covers(["legendary creature"], ogre)


def test_pool_with_bonus_sheets(db):
    # 201 by its number; Source has none, so its whole sheet; of the Special Guests only this set's
    assert set(db.pool("TST", ["ARC:201", "SRC:7", "SPG:3"])) - set(db.pool("TST")) == {"Archive Bolt", "Source"}


def test_pool_by_names(db):
    pool = db.named(["Archive Bolt", "Giant", "Mountain", "Alchemist", "Not on Arena"])
    assert set(pool) == {"Archive Bolt", "Giant", "Stomp", "Alchemist"}
    assert set(db.named(["Roast"])) == {"Roast"}  # not marked as a primary card
    assert db.named([]) == {}
