"""Turns the state into the overlay's lines: (text, Rating or Row, card or None)."""

from collections import Counter, namedtuple
from math import comb

from sidekick.cards import CREATURE, INSTANT, LAND, SORCERY
from sidekick.game import PAIRS
from sidekick.mana import COLORS, unit_symbol

# rate: win rate; gain: points above the average, in decks of your colors once there is a pair; both None if unknown
# pair: win rate in decks of your colors, 0 if they have too little data on the card, None while there is no pair
Rating = namedtuple("Rating", "rate gain best pair", defaults=(None,))
# The set's average win rate; pair: colors to rate by, or None; in_pair: the average there, None without data;
# chosen: is the pair the user's choice?
Average = namedtuple("Average", "rate pair in_pair chosen")
# A line of the table of two-color decks: pair like "UR" ("" in its head), win rates without and with a splash as
# text, and whether you draft that pair
Deck = namedtuple("Deck", "pair rates current")
Row = namedtuple("Row", "name lead note symbols", defaults=("", "", ()))  # lead: number in front of the name


def rate_pack(game, grps=None):
    """grps: card ids to rate, by default the pack's.
    -> ([(Rating, card)] in the order Arena shows the pack, the set's average, your colors, the average in decks of
    these). Unknown cards are (None, None); the last two are None while there is no pair, or no data for it."""
    rates = game.stats.rates if game.stats else {}
    average = sum(rates.values()) / len(rates) if rates else None
    pair = game.pair()
    in_pair = game.stats.rates_in(pair) if pair and rates else None
    if not in_pair:
        pair = None
    ranked, middle = in_pair or (rates, average)  # what the cards are compared by
    own = game.stats.pairs[pair] if pair else {}

    def rating(name):
        if name not in rates:
            return Rating(None, None, False, 0 if pair else None)
        return Rating(rates[name], ranked[name] - middle, ranked[name] == best, own.get(name, 0) if pair else None)

    cards = [game.db.card(grp) for grp in (game.pack[2] if grps is None else grps)]
    names = [c and c.name.split(" // ")[0] for c in cards]
    best = max((ranked[n] for n in names if n in ranked), default=None)
    rows = [(rating(n), c) if c else (None, None) for n, c in zip(names, cards)]
    return rows, average, pair, middle if pair else None


def rating_text(rating):
    """Like "55.2 (57.7)": the win rate, and in brackets that in decks of your colors if it is known."""
    rate = f"{rating.rate:.1f}" if rating.rate else "–"
    return f"{rate} ({rating.pair:.1f})" if rating.pair else rate


def render_badges(game):
    """A Rating or None for each card on Arena's draft screen, empty while that isn't open."""
    return [rating for rating, _ in rate_pack(game)[0]] if game.pack and game.drafting else []


def render_pack(game, grps=None):
    """grps: card ids of your picks or sealed pool to list instead of the pack, for the deck builder."""
    rows, average, pair, in_pair = rate_pack(game, grps)
    code = game.stats and game.stats.set_code
    heading = f"Your cards ({len(grps)})" if grps is not None else "Pack {}, pick {}".format(*game.pack[:2])
    out = [(Row(heading, note=code or ""), None)]
    if average:
        out.append((Average(average, pair or game.chosen, in_pair, bool(game.chosen)), None))
    out += [("Win rates when drawn, by 17Lands", None), ("", None)]
    if game.stats and game.stats.note:
        out += [(game.stats.note, None), ("", None)]
    return out + sorted((row for row in rows if row[1]), key=lambda row: (row[0].gain is None, -(row[0].gain or 0)))


def render_decks(game):
    """The win rate of each two-color deck, best first, after the heading for the divider; empty without data."""
    decks = game.stats.decks if game.stats else {}
    if not decks:
        return []

    def text(deck):
        return f"{decks[deck]:.1f}%" if deck in decks else "–"

    pair = game.pair()
    best = sorted(PAIRS, key=lambda p: -decks.get(p, 0))
    head = [("Games won by decks, by 17Lands", None), (Deck("", ("Two colors", "With splash"), False), None)]
    return head + [(Deck(p, (text(p), text(p + "+")), p == pair), None) for p in best]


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
        return render_pack(game), render_decks(game)
    picks = [grp for grps in game.picks.values() for grp in grps]
    if picks and not game.active():  # building a deck, or between games of a draft
        return render_pack(game, picks), render_decks(game)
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
