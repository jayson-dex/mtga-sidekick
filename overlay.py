"""MTG Arena Limited overlay: 17Lands win rates while drafting, opponent's instant-speed plays and your deck in games.

overlay.py                  runs in the background, shows itself while Arena is the active window
overlay.py --replay LOG     check the instant list against what opponents really cast in LOG
overlay.py --demo           show a made-up list without Arena, to try the window; Ctrl+C ends it

Only reads Arena's log and card database. Win rates are computed from 17Lands' public game data
(CC BY 4.0, https://www.17lands.com/public_datasets), downloaded once per set.
Card images come from Scryfall when the mouse rests on a card name.
"""

import signal
import sys

from sidekick.dlls import load_dlls

# Other modules of Sidekick are only imported in functions, after load_dlls(): they need the DLLs.


def replay(path):
    """For every instant/flash card an opponent cast from hand: did the list right before contain it?"""
    from sidekick.cards import CardDB
    from sidekick.game import Game

    game, hits, misses, last, on_stack = Game(CardDB(path)), 0, [], None, set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            for state in game.feed(line):
                if state.get("type") == "GameStateType_Full":
                    last, on_stack = None, set()
                for o in state.get("gameObjects", []):
                    zone = game.zones.get(o.get("zoneId"), {}).get("type")
                    if (
                        zone != "ZoneType_Stack"
                        or o["type"] != "GameObjectType_Card"
                        or o["ownerSeatId"] == game.me
                        or o["instanceId"] in on_stack
                    ):
                        continue
                    on_stack.add(o["instanceId"])
                    card = game.db.card(o["grpId"])
                    if card and card.instant and last:
                        names = {c.name for c, *_ in last["maybe"]} | {c.name for _, c in last["sure"]}
                        if card.name in names:
                            hits += 1
                        else:
                            misses.append((card.name, card.cost, f"mana {len(last['mana'])}", state["gameStateId"]))
                if game.active():
                    last = game.view()
    print(f"{path}\n  listed before cast: {hits}, missed: {len(misses)}")
    for m in misses:
        print("  MISSED", *m)


def demo():
    from sidekick.window import run_overlay

    signal.signal(signal.SIGINT, signal.SIG_DFL)  # tkinter would swallow Ctrl+C
    lines = [
        "Opponent: 3 open mana, 4 cards in hand",
        "",
        "On board or known",
        "Pinger (battlefield): {T}: Pinger deals 1 damage to any target.",
        "",
        "Could be in hand, by mana needed",
    ]
    lines += [f"Sample Instant {n}" + ("  (if discounted)" if n % 4 == 0 else "") for n in range(1, 16)]
    deck = ["Left in your deck (33)", *(f" 1 Sample Card {n}" for n in range(1, 17)), "17 Mountain"]
    run_overlay([[(line, None) for line in part] for part in (lines, deck)])


if __name__ == "__main__":
    load_dlls()
    if len(sys.argv) == 3 and sys.argv[1] == "--replay":
        replay(sys.argv[2])
    elif sys.argv[1:] == ["--demo"]:
        demo()
    else:
        from sidekick.window import run_overlay

        run_overlay()
