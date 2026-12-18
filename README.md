# MTGA Sidekick

Overlay for Magic: The Gathering Arena Limited (Windows).

- **Draft:** shows each card's win rate when drawn, in a list and on the cards in Arena. Win rates are calculated from
  [17Lands public game data](https://www.17lands.com/public_datasets) (CC BY 4.0).
  Once your picks settle on two colors, the number in brackets is the win rate in decks of these colors.
  The order, the bars and the gold card follow it. Cards without brackets have too little data there and are estimated.
  To pick the colors yourself for this draft, click the mana symbols next to the set average.
  Below the pack, a table shows how often decks of each color pair win, with and without a splash.
- **Games:** lists the instant-speed plays your opponent can afford: abilities on board,
  and every instant, flash card or discard/cycling effect of the set they could be holding.
  Cards that a permanent of theirs lets them cast as though they had flash are listed too.
  Bonus sheets count as part of the set. Booster contents come from
  [magic-sealed-data](https://github.com/taw/magic-sealed-data).
  Cubes are recognized by their cards, once 17Lands publishes data for them.
  Cycling that only draws a card or fetches a land is left out.
  Below that are the cards that can still be in your library: your deck minus every card of yours seen elsewhere.

## Install
1. Run `MTGA-Sidekick-Setup.exe`. It starts with Windows and shows itself whenever you are in Arena.
2. In Arena, turn on Options > Account > Detailed Logs (Plugin Support) and restart Arena.
3. Run Arena windowed or borderless.

Point at a card name to see the card. If the list doesn't fit, scroll the mouse wheel over it.
In a game, the upper list is what your opponent can do and the lower one is your deck. Each scrolls on its own. Drag the bar between them to give one more room.
The overlay is attached to the left side of Arena's window. The buttons in its bar, from left to right:
- **Settings:** text size, background opacity, detailed draw odds, ignoring any-color mana and win rates on cards.
  Detailed odds add decimals, more card types and the chance of a land within 3 draws.
  Ignoring any-color mana shortens the hand guesses: a Treasure or mana creature then only counts as the colors of your opponent's lands.
  Win rates on cards puts them on the cards in Arena's draft screen, also while the overlay is folded.
- **Detach:** drag the bar to move the overlay, and its edges or corners to resize it. Click again to attach it.
- **−** folds the overlay down to its bar, **+** expands it.

A green dot on the settings button means there is an update. Click "Update to ..." in the settings to install it, also during a game.
Right-click its icon next to the Windows clock to quit, or to turn off "Start with Windows". Start it again from the Start menu.
Uninstall under Windows Settings > Apps.

## Setup
Install Python 3.11+, then everything else for development with `python -m pip install -r requirements-dev.txt`.

## Build
Install Inno Setup 6 (`winget install JRSoftware.InnoSetup`), then run `build.bat`.
It runs the tests and writes `dist/MTGA-Sidekick-Setup.exe`.

## Changelog
Every pull request needs a file `changelog.d/<issue>.<type>.md` with a sentence for users, like `changelog.d/4.feature.md`.
Without an issue, use `+<any name>.<type>.md`. Types: `feature`, `bugfix`, and `internal` for what users won't notice.
After an update the overlay shows all but the internal ones.

## Release
On a branch, collect the changelog files into `CHANGELOG.md`:
```
py -m towncrier build --yes --version 0.0.4
```
Commit and open a pull request. Merging it publishes the release. This can also be the last step of a normal pull request.
GitHub Actions tests, builds and publishes the installer (about 5 minutes). Installed overlays offer it within an hour.
Local builds have no version and never look for updates.

## Code
- `overlay.py`: start here. Opens the window, or runs the `--replay` check.
- `sidekick/window.py`: follows the log and draws the window.
- `sidekick/game.py`: draft and game state from Arena's log, and what the opponent can play.
- `sidekick/render.py`: the lines the overlay shows. `sidekick/rows.py`: draws the ones with a card.
  `sidekick/pane.py`: a scrollable list of them.
- `sidekick/controls.py`: the slider and switch in the settings.
- `sidekick/tray.py`: the icon next to the clock, and starting with Windows.
- `sidekick/cards.py`, `sidekick/mana.py`: card database, mana costs.
- `sidekick/changelog.py`: what's new after an update.
- `sidekick/downloads.py`: 17Lands win rates, Scryfall images, updates, error log.

`python overlay.py --demo` shows a made-up list without Arena, to try the window.
`python demo.py draft` (random first pick) and `python demo.py game` (random game, opponent has open mana) run
the whole overlay without Arena running. Add a set code to change the set: `python demo.py game FDN`,
or part of a cube's name: `python demo.py draft powered`.
Add a card to give it to the opponent: `python demo.py game FDN "High Fae Trickster"`.
`python -m pytest` runs the tests. GitHub Actions runs them on every pull request and every push to `main`.
It also checks the code style with [Ruff](https://docs.astral.sh/ruff/).
Before committing, run `python -m ruff check --fix` and `python -m ruff format`.

## Limits
- 17Lands publishes game data about 3 weeks after a set's release. Until then there are no win rates.
- In Premier Draft, the first pack may not show.
- With the deck below the pack, win rates on the cards need a window of 16:9 or wider. If Arena changes its draft screen, they can be out of place.
- Your colors are read from your picks in the log. If Arena restarts during a draft with other players, it starts over with the picks after that.
- If a cube changed since 17Lands' last data, its new cards are missing from the hand guesses.
- Convoke, free spells and mana filter lands are not counted, so an empty list is no guarantee.

It only reads Arena's log and card database, and connects only to 17Lands' data
server (win rates), Scryfall (card images) and GitHub (updates).
Errors are written to `%LOCALAPPDATA%\MTGA Sidekick\error.log`.

Not affiliated with or endorsed by 17Lands or Scryfall. Unofficial Fan Content permitted under the Fan Content
Policy. Not approved/endorsed by Wizards. Portions of the materials used are property of
Wizards of the Coast. ©Wizards of the Coast LLC.
