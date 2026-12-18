from types import SimpleNamespace

import pytest

from sidekick.render import Average, Deck, Row, detailed_odds, rating_text, render, render_badges

WAITING = [("Waiting for a draft pack or a game...", None)], []


def test_draft_pack(game):
    assert render(game) == WAITING
    list(game.feed('Draft.Notify {"SelfPick":2,"SelfPack":1,"PackCards":"104,101,106,999"}'))
    assert game.stats.set_code == "TST"
    lines, deck = render(game)
    assert not deck
    assert lines[0][0] == Row("Pack 1, pick 2", note="TST")
    assert lines[1][0] == Average(pytest.approx(60.77), None, None, False)
    assert lines[2][0] == "Win rates when drawn, by 17Lands"
    # Best win rate first, cards without one last
    assert [card.name for _, card in lines[4:]] == ["Giant", "Bolt", "Ogre"]
    giant, bolt, ogre = [rating for rating, _ in lines[4:]]
    assert giant == (61.5, pytest.approx(0.73), True, None)
    assert bolt == (60.04, pytest.approx(-0.73), False, None)
    assert ogre == (None, None, False, None)
    game.stats.rates = {}  # still loading
    assert [rating for rating, card in render(game)[0] if card] == [(None, None, False, None)] * 3
    list(game.feed("[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {}"))
    assert render(game) == WAITING


def test_picks_after_the_draft(game):
    list(game.feed('Draft.Notify {"SelfPick":1,"SelfPack":1,"PackCards":"104,101,106,999"}'))
    game.stats.decks = {"BR": 55}
    list(game.feed('{"PickedCards":["101","104","106"]}'))  # a bot draft logs all picks so far
    list(game.feed("[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {}"))
    assert render(game) == WAITING  # not yet in the deck builder
    list(game.feed(scene("Draft", "DeckBuilder")))
    lines, decks = render(game)
    assert lines[0][0] == Row("Your cards (3)", note="TST")
    assert isinstance(lines[1][0], Average)
    assert [card.name for _, card in lines[4:]] == ["Giant", "Bolt", "Ogre"]  # best first, like a pack
    assert decks[0][0] == "Games won by decks, by 17Lands"
    list(game.feed(scene("DeckBuilder", "Home")))
    assert render(game) == WAITING


def scene(old, new):
    return f'{{"fromSceneName":"{old}","toSceneName":"{new}","timestamp":"1"}}'


def test_draft_pack_in_your_colors(game, monkeypatch):
    list(game.feed('Draft.Notify {"SelfPick":9,"SelfPack":1,"PackCards":"104,101,106,999"}'))
    monkeypatch.setattr(game, "pair", lambda: "BR")
    lines, _ = render(game)  # no data for the pair
    assert lines[1][0].pair is None and lines[4][0].pair is None
    game.stats.pairs = {"BR": {"Bolt": 64}}  # too little data on Giant, so it is rated by an estimate
    game.stats.rates_in = {"BR": ({"Bolt": 64, "Giant": 63}, 63.5)}.get
    lines, _ = render(game)
    assert lines[1][0] == Average(pytest.approx(60.77), "BR", 63.5, False)
    assert [card.name for _, card in lines[4:]] == ["Bolt", "Giant", "Ogre"]
    bolt, giant, ogre = [rating for rating, _ in lines[4:]]
    assert bolt == (60.04, 0.5, True, 64) and giant == (61.5, -0.5, False, 0) and ogre == (None, None, False, 0)
    assert [rating_text(r) for r in (bolt, giant, ogre)] == ["60.0 (64.0)", "61.5", "–"]
    assert render_badges(game) == [ogre, bolt, giant, None]  # the same on the cards
    game.stats.rates = {}  # still loading
    assert [rating for rating, card in render(game)[0] if card] == [(None, None, False, None)] * 3


def test_draft_pack_in_colors_you_chose(game):
    list(game.feed('Draft.Notify {"SelfPick":1,"SelfPack":1,"PackCards":"104,101,106,999"}'))
    game.chosen = "BR"
    assert render(game)[0][1][0] == Average(pytest.approx(60.77), "BR", None, True)  # no data on BR decks
    game.stats.pairs = {"BR": {"Bolt": 64}}
    game.stats.rates_in = {"BR": ({"Bolt": 64, "Giant": 63}, 63.5)}.get
    lines, _ = render(game)
    assert lines[1][0] == Average(pytest.approx(60.77), "BR", 63.5, True)
    assert [rating.pair for rating, card in lines[4:]] == [64, 0, 0]


def test_deck_win_rates_under_a_pack(game):
    list(game.feed('Draft.Notify {"SelfPick":1,"SelfPack":1,"PackCards":"104,101,106,999"}'))
    assert render(game)[1] == []  # no data yet
    game.stats.decks = {"BR": 55, "BR+": 51.25, "UR": 57, "WU+": 50}
    game.chosen = "BR"
    decks = [deck for deck, _ in render(game)[1]]
    assert decks[0] == "Games won by decks, by 17Lands"  # on the divider
    assert decks[1] == Deck("", ("Two colors", "With splash"), False)
    assert decks[2:4] == [Deck("UR", ("57.0%", "–"), False), Deck("BR", ("55.0%", "51.2%"), True)]
    assert len(decks) == 12 and decks[-1].rates == ("–", "–")  # all ten pairs; WU only with a splash


def test_badges_follow_the_draft_screen(game):
    def scene(old, new):
        list(game.feed(f'Client.SceneChange {{"fromSceneName":"{old}","toSceneName":"{new}","initiator":"User"}}'))

    assert render_badges(game) == []
    list(game.feed('Draft.Notify {"SelfPick":2,"SelfPack":1,"PackCards":"999,101,106,104"}'))
    ratings = render_badges(game)  # in Arena's order: Ogre, Bolt, Giant, unknown
    assert [r and r.rate for r in ratings] == [None, 60.04, 61.5, None]
    assert [bool(r and r.best) for r in ratings] == [False, False, True, False]
    scene("Draft", "Home")
    assert render_badges(game) == []
    scene("Home", "Store")
    assert render_badges(game) == []
    scene("Home", "Draft")
    assert render_badges(game) == ratings
    list(game.feed("[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {}"))
    assert render_badges(game) == []


def test_detailed_logs_off(game):
    list(game.feed("DETAILED LOGS: DISABLED"))
    assert "detailed logs are off" in render(game)[0][0][0]
    list(game.feed("DETAILED LOGS: ENABLED"))
    assert render(game) == WAITING


def test_opponents_plays(game, opponent):
    opponent()
    assert [t for t, _ in render(game)[0]] == [
        Row("Opponent: 2 open mana, 2 cards in hand", symbols=["R", "R"]),
        "",
        "On board or known",
        Row("Pinger", note="(battlefield): {T}: Pinger deals 1 damage to any target."),
        "",
        "Could be in hand, by mana needed",  # the number only on the first card that needs that much
        Row("Bolt", "1", symbols=["R"]),
        Row("Bargain", "2", "if discounted", ["4", "R"]),
        Row("Cycler", "", "{1}{R}, Discard this card: Draw two cards.", ["1", "R"]),
        Row("Stomp", symbols=["1", "R"]),
    ]
    opponent(hand=1)
    assert render(game)[0][0][0].name.endswith("1 card in hand")


def test_event_without_a_set(game, opponent):
    opponent()
    list(game.feed('matchGameRoomStateChangedEvent {"eventId": "Play"}'))
    assert "Not a Limited event: hand guesses off" in str(render(game))
    list(game.feed('{"deckCards":[101,103]}'))
    assert "Loading..." in str(render(game))


def test_deck(game, opponent):
    opponent()
    game.deck = [103, 103, 101, 104]
    assert [t for t, _ in render(game)[1]] == [
        "Left in your deck (0)",
        "Next draw: 50% land, 25% creature",
        Row("Bolt", "1", symbols=["R"]),
        Row("Ogre", "1", symbols=["2", "R"]),
        Row("Mountain", "2", symbols=[]),
    ]


def test_detailed_odds(game, opponent):
    def odds(*deck):
        game.deck = list(deck)
        return [t for t, _ in render(game, detailed=True)[1] if isinstance(t, str)][1:]

    opponent()
    # 2 lands, 2 creatures, an instant and a sorcery: no land in 3 draws is 4/6 * 3/5 * 2/4
    assert odds(103, 103, 104, 106, 101, 111) == [
        "Next draw: 33.33% land, 33.33% creature",
        "33.33% instant/sorcery, 0.00% other",
        "Land within 3 draws: 80.00%",
    ]
    assert odds(103, 101)[2] == "Land within 3 draws: 100.00%"  # fewer than 3 cards left
    assert odds(101)[2] == "Land within 3 draws: 0.00%"
    assert odds() == []


def test_detailed_odds_count_each_card_once():
    cards = {n: SimpleNamespace(types=t) for n, t in (("Relic", ["1"]), ("Golem", ["1", "2"]), ("Arbor", ["2", "5"]))}
    assert [t for t, _ in detailed_odds({"Relic": 2, "Golem": 1, "Arbor": 1}, cards)][:2] == [
        "Next draw: 25.00% land, 25.00% creature",
        "0.00% instant/sorcery, 50.00% other",
    ]
