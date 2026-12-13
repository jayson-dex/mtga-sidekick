"""Turns the state into the overlay's lines: (text, card or None)."""
from sidekick.cards import LAND
from sidekick.mana import COLORS


def render_pack(game):
    pack, pick, grps = game.pack
    rates = game.stats.rates if game.stats else {}
    rows = [(rates.get(c.name.split(" // ")[0]), c) for c in map(game.db.card, grps) if c]
    rows.sort(key=lambda row: -(row[0] or 0))
    out = [(f"Pack {pack}, pick {pick}", None),
           ("Win rates when drawn: data from 17Lands (17lands.com/public_datasets)", None), ("", None)]
    if game.stats and game.stats.note:
        out += [(game.stats.note, None), ("", None)]
    for rate, card in rows:
        colors = "".join(c for c in COLORS if c in card.colors) or "-"
        out.append((f"{f'{rate:.1f}%' if rate else '-':>6}  {colors:<5}  {card.name}", card))
    return out


def render_deck(game):
    cards = {c.name: c for c in map(game.db.card, game.deck) if c}  # by name: basics can have different art
    if not cards:
        return []
    size, left = game.library()
    rows = sorted((cards[n] for n in left), key=lambda c: (LAND in c.types, c.cost[0] + len(c.cost[1]), c.name))
    return [("", None), (f"LEFT IN YOUR DECK ({size})", None)] + [(f"{left[c.name]:>2} {c.name}", c) for c in rows]


def shorten(text):
    return text if len(text) < 90 else text[:87] + "..."


def render(game):
    """The overlay's lines as (text, card or None)."""
    if game.logs_off:
        return [("Arena's detailed logs are off. In Arena: Options > Account >", None),
                ("Detailed Logs (Plugin Support), then restart Arena.", None)]
    if game.pack:
        return render_pack(game)
    if not game.active():
        return [("Waiting for a draft pack or a game...", None)]
    v = game.view()
    out = [(f"Opponent: {v['mana']} open mana, {v['hand']} cards in hand", None)]
    if v["sure"]:
        out += [("", None), ("ON BOARD / KNOWN", None)]
        out += [(shorten(t), card) for t, card in v["sure"]]
    if not game.set_code:
        out += [("", None), ("Not a Limited event: hand guesses off", None)]
    elif v["maybe"]:
        out += [("", None), ("POSSIBLE IN HAND", None)]
        out += [(shorten(card.name + (f"  ({note})" if note else "")), card) for card, note in v["maybe"]]
    elif not v["sure"]:
        out += [("", None), ("Nothing found at this mana", None)]
    return out + render_deck(game)
