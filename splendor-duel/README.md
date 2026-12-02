# Splendor Duel

A self-taught bot for Splendor Duel (Marc André and Bruno Cathala, Space Cowboys) and a page to play
against it.  Unofficial; none of the game's artwork or card text is used, only the card numbers.

## Approach

The same recipe that worked for Dara and Toy Battle: AlphaZero-style self-play.  A tree search guided by
the network plays against itself; the network is trained to predict the search's move choice and the
game result; repeat.  What is specific to this game:

- **Hidden information and chance.** A player cannot see the order of the three decks or a card the
  opponent reserved from a deck top, and tokens come out of the bag at random.  Before each search
  everything the player to move cannot see is reshuffled ("a deal"); the search result is the sum over
  several deals.  The network's inputs contain only what the player to move can see.
- **One action per choice.** A turn is split into single choices (use a privilege, replenish, take a line
  of tokens, take a gold, pick the card to reserve, buy, pick the colour of a wild card, pick the token
  for a card effect, pick a royal card, discard), 380 actions in all, so the search handles every
  decision the rules give a player.
- **Cards by number.** Each of the 67 cards has its own inputs (where it is, what each player still has to
  pay for it) and its own buy/reserve outputs, so the network is a plain residual MLP
  (866 inputs, 384 wide, 4 blocks, 1.7M parameters) that evaluates about 65,000 positions a second on 4
  CPU cores and about 500 a second in a browser.
- **Symmetry.** The token board has 8 symmetries (the spiral only matters for the order of a random
  refill), so every training position is used under a random one of them.

## Rules implemented (`duel/engine.cpp`, tested in `tests/test_engine.py`)

- Set-up: 25 tokens (4 of each of 5 colours, 2 pearls, 3 gold) at random on the 5 × 5 board; pyramid of
  5 / 4 / 3 face-up cards of level 1 / 2 / 3; 3 privileges; 4 royal cards; the second player starts with a
  privilege.
- Optional, before the main action: spend privileges, each for one non-gold token of your choice; then
  replenish the board from the bag (the opponent takes a privilege).  Privileges come before replenishing.
- Main action, one of: take 1-3 adjacent tokens in a straight line, no gold (three alike or two pearls
  give the opponent a privilege); take a gold and reserve a face-up card or the unseen top of a deck
  (at most 3 reserved); buy a face-up or reserved card.
- If no main action is possible the board must be replenished first; if that is impossible too, the turn
  is passed.
- Card effects: play again; take a token of the card's colour from the board; take a privilege (from the
  table, else from the opponent); take a non-gold token from the opponent.  Wild cards join a colour you
  already own a card of and cannot be bought otherwise.
- 3rd and 6th crown: take a royal card (2 points + take a token from the opponent, 2 points + play again,
  2 points + a privilege, 3 points).  Royal points count for the total only.
- More than 10 tokens at the end of the turn: put the excess back in the bag.
- A player wins at the end of their turn with 20 points, 10 crowns, or 10 points on cards of one colour.

Simplifications: payment is automatic (own tokens first, gold only for what is missing); a game is a
draw after 200 turns.

## Where the card data comes from

`duel/cards.py` holds the numbers of the 67 jewel cards and 4 royal cards.  They were taken from one
open-source implementation and checked against a second, independent one; both agree on every card,
and the coloured cards show the game's five-fold colour symmetry exactly.  Rules were checked against
two rule sites.  I could not check against the printed rulebook or the official online implementation.

## Files

- `duel/engine.cpp` rules, features, batched tree search; `duel/engine.py` wrapper; `duel/cards.py` data
- `duel/model.py` network; `duel/arena.py` matches between agents; `train.py` self-play training
- `tests/test_engine.py` rule tests; `tests/test_web.py` + `tests/web_check.js` the browser port against
  the C++ engine and PyTorch; `tests/browser_check.js` plays the built page in headless Chromium
- `web/duel.js` rules, network and search in JavaScript; `web/template.html` the page;
  `web/build.py` builds `web/dist/` (page + weights, and a single-file standalone version)

## Play against it

    python web/build.py runs/main/latest.pt
    # open web/dist/splendor-duel-standalone.html

## Results

See the end of this file once training has run.
