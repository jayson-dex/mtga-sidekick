"""Turns the state into the overlay's lines: (text, Rating or Row, card or None)."""

from collections import Counter, namedtuple
from math import comb

from sidekick.cards import CREATURE, INSTANT, LAND, SORCERY
from sidekick.mana import COLORS, unit_symbol

Rating = namedtuple("Rating", "rate gain best")  # win rate, points above the average (both None if unknown)
Row = namedtuple("Row", "name lead note symbols", defaults=("", "", ()))  # lead: number in front of the name


def rate_pack(game):
    """-> ([(Rating, card)] in the order Arena shows the pack, average, colors of the decks these are for or None for
    all). Unknown cards are (None, None)."""
    rates = game.stats.rates if game.stats else {}
    average = sum(rates.values()) / len(rates) if rates else None
    pair = game.pair()
    in_pair = game.stats.rates_in(pair) if pair and rates else None
    if in_pair:
        rates, average = in_pair
    cards = [game.db.card(grp) for grp in game.pack[2]]
    found = [c and rates.get(c.name.split(" // ")[0]) for c in cards]
    best = max(filter(None, found), default=None)
    return (
        [
            (Rating(rate, rate and rate - average, bool(rate) and rate == best), c) if c else (None, None)
            for rate, c in zip(found, cards)
        ],
        average,
        pair if in_pair else None,
    )


def render_badges(game):
    """A Rating or None for each card on Arena's draft screen, empty while that isn't open."""
    return [rating for rating, _ in rate_pack(game)[0]] if game.pack and game.drafting else []


def render_pack(game):
    pack, pick, _ = game.pack
    rows, average, pair = rate_pack(game)
    kind = f"in {pair} decks" if pair else "when drawn"
    out = [(f"Pack {pack}, pick {pick}", None), (f"Win rates {kind}: data from 17Lands", None)]
    if average:
        out.append((f"{pair or 'Set'} average: {average:.1f}%", None))
    out.append(("", None))
    if game.stats and game.stats.note:
        out += [(game.stats.note, None), ("", None)]
    return out + sorted((row for row in rows if row[1]), key=lambda row: -(row[0].rate or 0))


def detailed_odds(left, cards):
    """Lines with the chances of your next draws. left: {name: copies}, not empty. Counts each card as one type only."""
    count = Counter()
    for name, copies in left.items():
        types = cards[name].types
        kind = next((k for k in (LAND, CREATURE, INSTANT, SORCERY) if k in types), "other")
        count[kind] += copies
    total = sum(left.values())
    land, creature, spell, other = (
        100 * n / total for n in (count[LAND], count[CREATURE], count[INSTANT] + count[SORCERY], count["other"])
    )
    draws = min(3, total)
    soon = 100 - 100 * comb(total - count[LAND], draws) / comb(total, draws)
    return [
        (f"Next draw: {land:.2f}% land, {creature:.2f}% creature", None),
        (f"{spell:.2f}% instant/sorcery, {other:.2f}% other", None),
        (f"Land within 3 draws: {soon:.2f}%", None),
    ]


def render_deck(game, detailed=False):
    cards = {c.name: c for c in map(game.db.card, game.deck) if c}  # by name: basics can have different art
    if not cards:
        return []
    size, left = game.library()
    rows = sorted((cards[n] for n in left), key=lambda c: (LAND in c.types, c.cost[0] + len(c.cost[1]), c.name))
    out = [(f"Left in your deck ({size})", None)]
    if left and detailed:
        out += detailed_odds(left, cards)
    elif left:
        land, creature = (
            100 * sum(left[c.name] for c in rows if kind in c.types) / sum(left.values()) for kind in (LAND, CREATURE)
        )
        out.append((f"Next draw: {land:.0f}% land, {creature:.0f}% creature", None))
    return out + [(Row(c.name, str(left[c.name]), symbols=c.symbols), c) for c in rows]


def render_maybe(plays):
    """Cheapest first; only the first card of each mana value shows the number."""
    out, last = [], None
    for card, note, mana, symbols in sorted(plays, key=lambda play: play[2]):
        out.append((Row(card.name, str(mana) if mana != last else "", shorten(note), symbols), card))
        last = mana
    return out


def shorten(text):
    return text if len(text) < 90 else text[:87] + "..."


def render(game, detailed=False, ignore_any=False):
    """The overlay's lines as (text, Rating or Row, card or None). -> (upper list, lower list: your deck or empty)
    detailed: show more about the chances of your next draws. ignore_any: see Game.view()"""
    if game.logs_off:
        return [
            ("Arena's detailed logs are off. In Arena: Options > Account >", None),
            ("Detailed Logs (Plugin Support), then restart Arena.", None),
        ], []
    if game.pack:
        return render_pack(game), []
    if not game.active():
        return [("Waiting for a draft pack or a game...", None)], []
    v = game.view(ignore_any)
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
    return out, render_deck(game, detailed)
