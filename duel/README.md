# Two-player training harness

The trainer runs CPU PPO with masked legal moves, seat-specific returns and a
four-checkpoint opponent pool. After the first snapshot, 30% of games on
average use a frozen opponent. Each update splits games evenly between two
rules configurations. The evaluation swaps seats on identical seeds against
the initial model and reports each configuration separately.

## Reproduce the synthetic check

Run from this directory with Python and PyTorch.

```bash
python test_train.py
python train.py fixture /tmp/bidding.pt --updates 30 --games 64 --pairs 128 --seed 42
```

Use a fresh checkpoint path for a new run. A second invocation adds updates.
The checkpoint contains both agents, optimizer, snapshot league and random
states. The resume test checks exact CPU weights across an interrupted run.

The fixture is a synthetic sealed-bid test. The optional mode increases
the bid limit. Its results apply only to this test. With seed 42 and 1,920
games, the base check scored 250 wins, 2 losses and 4 draws, and the larger
action set scored 148 wins, 80 losses and 28 draws against the untrained model.

## Game module contract

Supply an importable module name as the first argument. The module defines
a string `SCHEMA`, integer `FEATURES` and `ACTIONS`, and a class
`Game(seed, first, expanded)`. Change the schema whenever the observation,
action mapping or rules change. Keep game randomness local to the seed.

- `player` gives the seat to act (0 or 1), including extra turns and reactions.
- `observation()` returns a fixed-length numeric vector visible to that seat.
- `legal()` returns a nonempty list of action IDs in the shared action space.
- `step(action)` advances the game and returns None, winning seat 0 or 1, or 2 for a draw.

Each game must terminate within 4,096 choices. No published card set or
game-specific model is included.
