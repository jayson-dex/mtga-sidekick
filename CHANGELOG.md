# Changelog

<!-- towncrier release notes start -->

## 0.1.2 (2026-12-18)

### New

- In the deck builder after a draft, and in sealed events, the overlay lists your cards, best win rate first, and the win rates of two-color decks. This works after restarting Arena too. (#22)

### Fixed

- Clicks in the top left corner of the screen work again while Arena is in the background. Until the first draft, an invisible part of the overlay stayed there and caught them.


## 0.1.1 (2026-12-18)

### New

- Sidekick no longer updates itself. A green dot on the settings button means there is an update, and a button in the settings installs it. (Sidekick restarts and picks up your running game.) (#28)
- Once your draft picks settle on two colors, the win rate in decks of these colors is shown in brackets behind the normal one. The best pick and the order of the list follow it. A click on the colors next to the set average lets you pick them yourself, for the current draft. Below the pack, a table shows the win rate of each two-color deck, with and without a splash. (#42)
- The overlay has a new look: a thin frame instead of thick borders, and settings with proper sliders and switches.

### Internal

- All files use LF line endings, so edits on Windows and elsewhere stop flipping them.
- Tidied up the code: the ruff and towncrier settings are now in pyproject.toml, and the window's layout helpers are in sidekick/layout.py. Pushes to main now also build the installer and start the built program.


## 0.1.0 (2026-12-16)

### New

- In a draft, each card's win rate is also shown on the card itself in Arena. "Win rates on cards in drafts" in the settings turns this off. (#8)
- "Ignore any-color mana in hand guesses" in the settings shortens the list of cards your opponent could hold: Treasures and mana creatures then only count as the colors of their lands. (#24)
- "Detailed draw odds" in the settings shows the chances of your next draw with two decimals and for more card types, and how likely you draw a land within 3 draws. (#25)
- What's new after an update is easier to read: clear headings for versions and changes, and no more issue numbers. (#31)
- A slider in the settings makes the overlay's background translucent. The text stays solid.
- Sidekick now has an icon next to the Windows clock. Right-click it to quit or to stop Sidekick from starting with Windows. The Start menu has an entry to start it again, and the program has the same icon everywhere.

### Fixed

- The overlay no longer fails to start with "DLL load failed" when another program, like a virus scanner, briefly locks its files.
- The settings no longer open behind the overlay.

### Internal

- Code style is now checked with Ruff.


## 0.0.5 (2026-12-14)

### New

- Cubes work: win rates in the draft and the opponent's possible cards in games, once 17Lands has data for the cube. (#6)
- The instant list includes the cards of a set's bonus sheet, like Special Guests or the Mystical Archive. (#13)
- The instant list includes cards that an opponent's permanent lets them cast at instant speed, like creatures with Radagast of Rhosgobel. (#14)
- In a game, your opponent's plays and your deck are two lists that scroll separately. Drag the bar between them to give one more room.
- The overlay is attached to the left side of Arena. Buttons in its bar fold it, open the settings with the text size, and detach it to move and resize it.


## 0.0.4 (2026-12-13)

### New

- New look: every card has a color strip and its mana cost, and the opponent's open mana is shown as symbols. (#2)
- Draft picks show a bar for how far their win rate is above or below the set's average. The best pick is gold. (#2)
- Your deck list shows the chance that your next draw is a land or a creature. (#2)
- The overlay shows what's new after an update. (#4)
- Drag the overlay's edges or corners to resize it. Point at its title bar to set the text size. (#7)
