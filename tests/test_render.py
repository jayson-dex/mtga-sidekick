from sidekick.render import render

WAITING = [("Waiting for a draft pack or a game...", None)]


def test_draft_pack(game):
    assert render(game) == WAITING
    list(game.feed('Draft.Notify {"SelfPick":2,"SelfPack":1,"PackCards":"104,101,106,999"}'))
    assert game.stats.set_code == "TST"
    lines = [t for t, _ in render(game)]
    assert lines[0] == "Pack 1, pick 2"
    # Best win rate first, cards without one last
    assert lines[3:] == [" 61.5%  R      Giant", " 60.0%  R      Bolt", "     -  R      Ogre"]
    list(game.feed("[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {}"))
    assert render(game) == WAITING


def test_detailed_logs_off(game):
    list(game.feed("DETAILED LOGS: DISABLED"))
    assert "detailed logs are off" in render(game)[0][0]
    list(game.feed("DETAILED LOGS: ENABLED"))
    assert render(game) == WAITING


def test_opponents_plays(game, opponent):
    opponent()
    assert [t for t, _ in render(game)] == [
        "Opponent: 2 open mana, 2 cards in hand", "",
        "ON BOARD / KNOWN", "Pinger (battlefield): {T}: Pinger deals 1 damage to any target.", "",
        "POSSIBLE IN HAND", "Bargain  (if discounted)", "Bolt",
        "Cycler  ({1}{R}, Discard this card: Draw two cards.)", "Stomp"]
