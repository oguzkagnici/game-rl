# Hubworld: Aidalon

A rules engine for the two-player card game *Hubworld: Aidalon* (Earthborne Games), as the base for a
self-play bot. Unlike the other games in this repository the two sides are not symmetric: each player
brings their own 37-card deck.

**Status: engine only.** The four starter decks (88 different cards) are implemented and tested.
Network, search, training and a page to play against the bot come next.

## Layout

| Path | What |
|---|---|
| `data/cards.json`, `data/starters.json` | Card data and the four starter decks (text only, no artwork) |
| `hub/core.h` | Game state, turn structure, delves, reaction windows |
| `hub/effects.h` | The abilities of the 88 cards |
| `hub/cards_gen.h` | Card numbers generated from `data/cards.json` by `hub/gen_cards.py` |
| `hub/native.cpp` | C interface, a consistency check and a random-game fuzzer |
| `hub/engine.py` | Python wrapper (builds `libhub.so` on first use) |
| `tests/test_engine.py` | 34 rule and card checks |

The core uses no standard library, so the same code also compiles to WebAssembly for a browser page.

```bash
python tests/test_engine.py
```

## How the game is run

The game is a stack of frames (game, round, action, delve, engagement, effect, ...). The engine advances
until a player has a real choice, then stops; forced choices with one option are taken automatically.
Things that happen (a card forged, staged, played, leaving the grid) are queued as events and open
reaction windows before the next step.

Random play: about 310 decisions and 10 rounds per game, about 4,500 games per second on one core.

## Simplifications

- Both decklists are known to both players (hidden: order of the Networks, cards in hand, face-down cards).
- The "unique" rule is not enforced (the card data has no field for it).
- Optional abilities that cost nothing always resolve.
- Instant windows are skipped for a player with no legal instant.
- Dodge can only be played by the engaging player; Proper Procedures only by the defender.
- A mulligan is chosen card by card.
- A game is a draw after 40 rounds, or if both Networks run out at the same refresh.

## Sources

Rules: the official rulebook (Earthborne Games). Card data and starter decklists: Aidalon Online
(aidalononline.com), used with the permission its owner gave. No card artwork is used.
