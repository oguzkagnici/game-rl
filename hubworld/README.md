# Hubworld: Aidalon

A rules engine for the two-player card game *Hubworld: Aidalon* (Earthborne Games), as the base for a
self-play bot. Unlike the other games in this repository the two sides are not symmetric: each player
brings their own 37-card deck.

**Status: training.** The four starter decks (88 different cards) are implemented and tested, and a
network is learning them by self-play. Results and a page to play against the bot come next.

## Layout

| Path | What |
|---|---|
| `data/cards.json`, `data/starters.json` | Card data and the four starter decks (text only, no artwork) |
| `hub/core.h` | Game state, turn structure, delves, reaction windows |
| `hub/effects.h` | The abilities of the 88 cards |
| `hub/cards_gen.h` | Card numbers generated from `data/cards.json` by `hub/gen_cards.py` |
| `hub/native.cpp` | C interface, a consistency check and a random-game fuzzer |
| `hub/search.h` | What a player sees (network inputs), re-dealing hidden cards, tree search |
| `hub/engine.py` | Python wrapper (builds `libhub.so` on first use) |
| `hub/model.py` | Policy/value network |
| `hub/arena.py` | Matches between players (network, search without a network, random) |
| `train.py` | Self-play training |
| `tests/test_engine.py` | 34 rule and card checks |

The core uses no standard library, so the same code also compiles to WebAssembly for a browser page.

```bash
python tests/test_engine.py
python train.py --hours 6        # resumes from runs/main
```

## How the bot works

- **Hidden cards.** A player does not see the rival's Council, Network, Archives or face-down grid cards, nor
  the order of their own Network. Before each search those cards are dealt again at random (a face-down grid
  card is never a moment), the search runs on that deal, and the results of several deals are added up.
- **Network.** A position is a list of about 150 active inputs out of 5,276 (what is asked, legal choices,
  both grids card by card, counts per card for each pile, the rival's unseen cards as one pool). The first
  layer sums one table row per input; a residual MLP gives a policy over 241 choices and a value.
- **Training.** Each self-play game draws both decks and the first player at random, so one network plays
  every deck against every deck.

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
