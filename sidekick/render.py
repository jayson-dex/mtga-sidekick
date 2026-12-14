"""Turns the state into the overlay's lines: (text, Rating or Row, card or None)."""
from collections import namedtuple

from sidekick.cards import CREATURE, LAND
from sidekick.mana import COLORS, unit_symbol

Rating = namedtuple("Rating", "rate gain best")  # win rate, points above the set's average (both None if unknown)
Row = namedtuple("Row", "name lead note symbols", defaults=("", "", ()))  # lead: number in front of the name


def render_pack(game):
    pack, pick, grps = game.pack
    rates = game.stats.rates if game.stats else {}
    rows = [(rates.get(c.name.split(" // ")[0]), c) for c in map(game.db.card, grps) if c]
    rows.sort(key=lambda row: -(row[0] or 0))
    average = sum(rates.values()) / len(rates) if rates else None
    out = [(f"Pack {pack}, pick {pick}", None),
           ("Win rates when drawn: data from 17Lands", None)]
    if rates:
        out.append((f"Set average: {average:.1f}%", None))
    out.append(("", None))
    if game.stats and game.stats.note:
        out += [(game.stats.note, None), ("", None)]
    for rate, card in rows:
        out.append((Rating(rate, rate and rate - average, bool(rate) and rate == rows[0][0]), card))
    return out


def render_deck(game):
    cards = {c.name: c for c in map(game.db.card, game.deck) if c}  # by name: basics can have different art
    if not cards:
        return []
    size, left = game.library()
    rows = sorted((cards[n] for n in left), key=lambda c: (LAND in c.types, c.cost[0] + len(c.cost[1]), c.name))
    out = [(f"Left in your deck ({size})", None)]
    if left:
        land, creature = (100 * sum(left[c.name] for c in rows if kind in c.types) / sum(left.values())
                          for kind in (LAND, CREATURE))
        out.append((f"Next draw: {land:.0f}% land, {creature:.0f}% creature", None))
    return out + [
        (Row(c.name, str(left[c.name]), symbols=c.symbols), c) for c in rows]


def render_maybe(plays):
    """Cheapest first; only the first card of each mana value shows the number."""
    out, last = [], None
    for card, note, mana, symbols in sorted(plays, key=lambda play: play[2]):
        out.append((Row(card.name, str(mana) if mana != last else "", shorten(note), symbols), card))
        last = mana
    return out


def shorten(text):
    return text if len(text) < 90 else text[:87] + "..."


def render(game):
    """The overlay's lines as (text, Rating or Row, card or None). -> (upper list, lower list: your deck or empty)"""
    if game.logs_off:
        return [("Arena's detailed logs are off. In Arena: Options > Account >", None),
                ("Detailed Logs (Plugin Support), then restart Arena.", None)], []
    if game.pack:
        return render_pack(game), []
    if not game.active():
        return [("Waiting for a draft pack or a game...", None)], []
    v = game.view()
    opponent = f"Opponent: {len(v['mana'])} open mana, {v['hand']} card{'s' * (v['hand'] != 1)} in hand"
    mana = sorted(map(unit_symbol, v["mana"]), key=lambda s: (COLORS + "C(*").index(s[0]))
    out = [(Row(opponent, symbols=mana), None)]
    if v["sure"]:
        out += [("", None), ("On board or known", None)]
        out += [(Row(card.name, note=shorten(t.removeprefix(card.name).strip())), card) for t, card in v["sure"]]
    if not game.set_code and not game.pool:
        out += [("", None), (game.cube.status if game.cube else "Not a Limited event: hand guesses off", None)]
    elif v["maybe"]:
        out += [("", None), ("Could be in hand, by mana needed", None)]
        out += render_maybe(v["maybe"])
    elif not v["sure"]:
        out += [("", None), ("Nothing found at this mana", None)]
    return out, render_deck(game)
