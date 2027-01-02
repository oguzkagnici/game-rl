# 101 Okey

A bot for 101 Okey, the Turkish tile game (four players, alone or in two teams), trained by self-play only.

## Rules played

Sources: [Pagat](https://pagat.com/rummy/okey101.html), [okey.gg](https://okey.gg/101/rules/),
[Altinstar](https://altinstar.com/en/how-to-play-okey/okey-101-rules). Where they differ:

| Question | Here |
| --- | --- |
| Opening threshold | 101 points or 5 pairs, and it rises: beat the highest opening so far (`FIXED` keeps it at 101 / 5) |
| Teams (`TEAM`, eşli) | Seats 0+2 against 1+3. Beat only the other team's openings; once the partner is open the same way, 101 / 5 is enough. The finisher's partner scores nothing |
| Taking the discard | Only if it is used in the same turn |
| Joker on the table | Stays there |
| Opened with pairs | May add pairs and lay off on runs and sets, never lay a new run or set. Opened with points: no pairs |
| Finish | -101; doubled for a pairs hand or for opening and finishing in one turn on a fresh table, and again for throwing the joker last. The others' scores are multiplied alike |
| Left in hand | Tile values (twice for pairs), 101 per joker, not doubled; never opened: 202 |
| Penalties | 101 for throwing a playable tile or a joker, except as the finishing discard |
| The stock runs out | Hands are scored as above without a finisher; nothing if nobody opened (`DEAD0`: only jokers count) |
| All four open with pairs | The hand is void |

Left out: pairing with the indicator, bonuses for very high openings, and the extra penalty when the next
player opens with your discard.  One simplification: a player who opens or lays melds lays the best arrangement the solver finds
(with the option to hold a joker back), so the choices are when, not which melds.

## Files

`solver.h` finds the best arrangement of a hand exactly (tested against brute force), `game.h` has the rules,
`native.cpp` the network inputs and scripted bots, `engine.py` the Python side, `model.py` the networks,
`train.py` the first training (actor-critic), `expert.py` the second (learning from look-ahead), `arena.py` matches in which every deal is replayed with swapped seats.

## Playing against it

`python web/build.py` (needs `pip install ziglang`) writes `web/dist/okey101-standalone.html`, and `okey101-tr.html` (the same in Turkish, words in `web/tr.py`), which open from disk: you against three
bots, alone or with a bot partner. The engine runs as WebAssembly (`web/wasm.cpp`), the network in JavaScript, and the
look-ahead is the one measured below (6 ideas, 200 reshuffles). On the page you may also lay exactly the tiles you select.
`node tests/browser_check.js <out dir> [team] [width] [en|tr]` plays three hands through the page's buttons.

## Method

No human games are used in either stage.

1. `train.py`, 1.9 hours: actor-critic (PPO) self-play. The policy sees only what a player sees; the value,
   used only in training, also sees the other hands and the next four tiles. The reward is points better than
   the table (solo) or than the other team. Half the tables are team tables; 25% of hands include earlier versions.
   It stalled level with the careful scripted bot: one result is too noisy to show which discard was better.
2. `expert.py`, 5.6 hours in three blocks: in each self-play position up to 8 actions are tried in the same 8 reshuffles of the
   unseen tiles, played out by the careful bot, and the policy moves towards what did better.

`arena.Search` uses the same look-ahead while playing (the network's 6 best ideas, 200 reshuffles).

## Results

Points per hand better than the opponent, every deal replayed with swapped seats, 95% intervals:

| | Solo | Teams |
| --- | --- | --- |
| Stage 1 (`runs/main/iter00398.pt`) against careful | -0.4 ± 0.9 | +2.3 ± 1.6 |
| Stage 2 (`runs/expert/iter00271.pt`) against careful | +3.4 ± 0.9 | +7.1 ± 1.6 |
| Stage 2 against stage 1 | +3.5 ± 1.0 | +5.8 ± 1.5 |
| Stage 2 with look-ahead against careful | +10.1 ± 2.7 | +19.6 ± 4.4 |
| Stage 2 with look-ahead against stage 2 | +4.3 ± 2.7 | +7.3 ± 4.1 |
| Stage 2, second block (`runs/expert/iter00549.pt`) against careful | +5.1 ± 0.8 | +9.7 ± 1.3 |
| Second block against `iter00271.pt` | +1.6 ± 0.7 | +1.9 ± 1.2 |
| Second block with look-ahead against careful | +11.4 ± 2.3 | not measured |
| Third block (`runs/expert/iter00810.pt`, current) against careful | +6.4 ± 0.8 | +10.4 ± 1.4 |
| Third block against `iter00549.pt` | +0.8 ± 0.7 | +0.5 ± 1.2 |
| **Current with look-ahead against careful** | **+11.7 ± 2.3** | **+20.3 ± 3.7** |
| Current with look-ahead against careless | +92.0 ± 7.2 | +108.5 ± 11.3 |
| Current with look-ahead against the network alone | +5.1 ± 2.3 | +7.1 ± 3.9 |

Not measured against people. This kind of training has levelled off.

Tried without success: `belief.py` estimates where each unseen tile is (held-out error 1.212 against 1.266 for knowing
nothing). Dealing the look-ahead's reshuffles by it changed nothing measurable: -1.3 ± 2.0 solo and +0.5 ± 3.4 in teams
against the same look-ahead without it. It is off by default.

## How much is luck

Scripted bots on the same deals (4,000 solo or 2,000 team hands), points per hand:

| | Solo | Teams |
| --- | --- | --- |
| Careful against careless | +91.5 ± 3.4 | +97.6 ± 5.0 |
| Spread of a single hand | 145 | 171 |

Skill matters a lot over a game of 11 hands, and little in one hand.
