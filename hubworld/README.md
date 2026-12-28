# Hubworld: Aidalon

A rules engine for the two-player card game *Hubworld: Aidalon* (Earthborne Games), as the base for a
self-play bot. Unlike the other games in this repository the two sides are not symmetric: each player
brings their own 37-card deck.

**Status: all 164 cards of the set are implemented, and one model plays the four starter decks and 20
tournament and community decks; training continues.**
`web/` builds a page to play against it.

## Rebuilding the historical round 1167 model

[rebuild.py](rebuild.py) runs the historical source revisions from a full Git
clone, including their original rules, feature tables, deck samplers and
training defaults. It bypasses the experimental changes on this branch. The
original seeds, commands, in-flight games, optimizer snapshots and replay
contents are unavailable. The JSONL files are aggregate statistics. This
reconstructs the procedure and yields a new model with different weights.

Use Linux, Git with full history, tar, g++ with OpenMP, Python, NumPy and CPU
PyTorch. Use a dedicated output directory on durable storage with several GB
free. The original log reports 20.7 hours on four cores excluding discarded
updates. Runtime varies with CPU and disk throughput.

```bash
cd hubworld
python tests/smoke_rebuild.py
python -u rebuild.py ../hubworld-rebuild
```

The smoke test runs one reduced update per revision with synthetic iteration
counters. It checks checkpoint, replay and model compatibility only. The
second command runs the full reconstruction. Key training settings follow.

| Rounds | Revision | Source and transition |
|---|---|---|
| 1–145 | ad4a4ce | Four starters, 384-wide policy, four blocks. Full searches use two deals × 100 simulations and 12,000 retained positions per round. |
| 146–400 | d8276fb | Resume optimizer and replay. Switch to one deal × 400 simulations on fewer choices and 4,000 retained positions per round. |
| 271–410 | 9b92220 | Restore round 270 weights without Adam state, retain the round 400 replay and apply the card memory fix. |
| 411–615 | d5b1edc | Initialize the oracle critic from round 410. |
| 616–815 | 0c8a2b3 | Initialize from 615 and introduce all 164 cards and mixed decks. |
| 816–910 | 84f127e | Initialize from 815 with oracle and TD mix 0.5. |
| 911–1000 | f26b278 | Initialize from 910 and add slot features. Continuing TD mix 0.5 is an assumption because there is no slots log. |
| 1001–1167 | 6146741 | Initialize PPO from round 1000 with its historical defaults, including 30% snapshot opponents. |

The rollback matters. Round 400 in the main log ends at 2,757,309 cumulative
positions. The fix log jumps from 2,235,249 at round 270 to 2,761,310 at
round 271. This supports reusing the later replay buffer. The launcher runs
1,297 updates in total. It uses round boundaries instead of timed cutoffs,
two CPU threads by default and a new base seed of 116700 plus the stage index.
It does not recreate incidental process restarts or evaluation timing.

### Saving and resuming

Re-run the same command with the same output directory, seed and thread
count to resume. The last completed stage has a done marker. The current
stage stores its log and rolling `latest.pt`. Search saves optimizer state
and a separate replay file every two rounds (also on round 1 and stage exit).
Earlier replay files are retired once their stage is no longer needed. PPO
restores weights and the opponent league but starts a new optimizer on
restart. Interruptions can lose recent replay data and reset the sampling
streams. There is no guarantee of a bit-identical continuation.

The completed model is `../hubworld-rebuild/ppo/latest.pt`. Earlier
milestones remain under their respective stage directories. Keep a copy of
the run outside any temporary machine. The following command creates a
verified ZIP containing the recipe, logs, milestone weights, stage markers,
latest checkpoints and remaining replay data. Choose a new ZIP name each
time. If training changes files during the copy, retry after the next save.

```bash
python rebuild.py ../hubworld-rebuild --backup ../hubworld-backup.zip
unzip ../hubworld-backup.zip -d ../hubworld-restored
python -u rebuild.py ../hubworld-restored
```

## Experimental PPO training

The original policy receives one pooled list of known rival cards. The search keeps
known cards in their locations, but the policy cannot distinguish a known Archives
card from a known Network card with the same identity. The new inputs add counts
for those two locations and flag a known top card. They use only the engine's
visibility flags. The original pooled inputs remain. Older weights load with zero
contribution from the new rows. Start a fresh training directory with `--init`
because the indices used by the critic in old search replay files have moved.

Run from `hubworld/` with NumPy, PyTorch and g++ installed.

```bash
python tests/test_engine.py
g++ -std=c++17 tests/memory.cpp -o /tmp/hub-memory && /tmp/hub-memory
python tests/test_memory.py
```

For a controlled experiment, use three empty output directories and the same
starting checkpoint. Substitute your local path to round 1167. Checkpoints under
`runs/*/latest.pt` and `runs/*/iter*.pt` are ignored by Git. With no local
checkpoint, replace `--init "$base"` in each training command with `--scratch`.
That tests learning from random weights and does not measure progress over 1167.

```bash
base=runs/ppo/latest.pt
python ppo.py --init "$base" --run runs/control --seed 42 --updates 50 --no-memory
python ppo.py --init "$base" --run runs/memory --seed 42 --updates 50
python ppo.py --init "$base" --run runs/defense --seed 42 --updates 50 --defense-entropy 0.01
python paired.py runs/memory/latest.pt runs/control/latest.pt
python paired.py runs/defense/latest.pt runs/memory/latest.pt
python paired.py runs/defense/latest.pt "$base" --seed 1831
```

The control continues PPO without the new inputs. The second run isolates location
information. The third adds 0.01 to the default 0.005 entropy coefficient during
defender instant windows in delves. This encourages trying alternatives without
assuming passing is a mistake. The log's `defense_pass` counts learner passes
among all such windows, including forge and collect opportunities. It is a
different measure from the card/ability usage statistic below.

The paired evaluation swaps models on each initial deal and reports starter and
community results separately. Repeat promising comparisons on fresh seeds and
with `--sims 250 --pairs 64` to check search play. Check against the original
checkpoint as well as equal-budget controls. A drop in passes alone is insufficient
evidence of improvement. The small experiment below uses a separate starting point.

### Compact CPU experiment

The repository did not include a round 1167 checkpoint. These runs started from
the same random weights with a 96-wide, two-block policy and the oracle/slot
critic. Each trained for 50 updates on one seed. This tests early training only.
The results cannot establish an improvement over the deployed bot.

Reproduce from `hubworld/` using fresh run directories, Python 3.12 and CPU
PyTorch 2.16. All matches use first choices. Each pair uses one initial deal
twice with models exchanged. Draws count half.

```bash
args=(--scratch --dim 96 --blocks 2 --threads 2 --seed 42 --games 32
      --iter-positions 4096 --batch 1024 --lr 0.0003 --updates 50 --save-every 25)
python ppo.py "${args[@]}" --run runs/control --no-memory
python ppo.py "${args[@]}" --run runs/memory
python ppo.py "${args[@]}" --run runs/defense --defense-entropy 0.01
python paired.py runs/control/iter0050.pt runs/control/iter0000.pt --pairs 64 --seed 1831
python paired.py runs/memory/iter0050.pt runs/control/iter0050.pt --pairs 128 --seed 917
python paired.py runs/defense/iter0050.pt runs/memory/iter0050.pt --pairs 128 --seed 917
python paired.py runs/defense/iter0050.pt runs/control/iter0050.pt --pairs 128 --seed 917
```

| First policy vs second | Starter W/L/D | Community W/L/D | Combined score |
|---|---|---|---|
| Control vs initial | 93/35/0 | 81/45/2 | 68.4% |
| Memory vs control | 129/125/2 | 122/134/0 | 49.2% |
| Defense vs memory | 136/120/0 | 109/147/0 | 47.9% |
| Defense vs control | 131/123/2 | 122/131/3 | 49.9% |
| Memory vs same model with memory rows zeroed | 119/135/2 | 128/128/0 | 48.4% |

The last match repeated seed 917 and 128 pairs per deck group after setting
the baseline copy's final `3 * NC` policy embedding rows to zero at inference.
The three runs completed 889, 930 and 884 games respectively. Across updates
41–50 the learner passed in 45.9%, 40.6% and 40.7% of defensive windows.
Neither change showed a convincing overall gain. Keep the original model for
play. For the next experiment, collect defensive windows and compare passing
against each legal response on matched continuations. Measure how often a pass
misses a better outcome before changing exploration again.

### Counterfactual defense experiment

Starting with the compact control at update 50, play 384 more games with the
usual deck mix. Sample moves from the policy at 25% of decisions and play
greedily otherwise. Keep four random defensive delve windows per game.
For each window, clone the full game and its RNG once per legal move, including
pass. Force that move, then play both sides greedily to the end. The adapter
sees only the public decision type and delve location and the acting player's
legal moves. The hidden deal affects training outcomes only.

The 1,536 windows produced 3,563 continuations. Fit on 288 source games and
hold out every fourth game (96 games). For each family of responses, add
`log((gains + 5) / (losses + 5))` to its policy logits in defensive windows.
Gains and losses are summed changes in game score relative to passing, with
a draw worth half. The five added to each side shrink rare responses toward
zero. The [learned offsets](runs/counterfactual/bias.json) are specific to this
control checkpoint. This is a Python greedy-play experiment only.

On the 384 held-out windows the original policy passed 270 times. In 20 of
those cases another move improved the realized score. Across all 384 windows,
25 had a better alternative. The adapter changed 58 choices, with three better
outcomes, three worse and 52 unchanged. These comparisons use a single hidden
deal and continuation per action. They cannot identify the optimal play given
the defender's information.

Run from `hubworld/` with the compact checkpoints described above.

```bash
base=runs/control/iter0050.pt
python counterfactual.py "$base" /tmp/defense.npz --games 384 --windows 4 --seed 3027
for opponent in control memory defense; do
    python paired.py "$base" "runs/$opponent/iter0050.pt" --defense-bias /tmp/defense.json --pairs 256 --seed 4231
done
for opponent in memory defense; do
    python paired.py "$base" "runs/$opponent/iter0050.pt" --pairs 256 --seed 4231
done
```

Each row uses 512 starter and 512 community games with exchanged seats.

| Candidate | Opponent | Starter W/L/D | Community W/L/D | Score |
|---|---|---|---|---|
| Adjusted | control | 246/262/4 | 241/266/5 | 48.00% |
| Adjusted | memory | 242/264/6 | 229/278/5 | 46.53% |
| Adjusted | defense | 214/293/5 | 267/240/5 | 47.46% |
| Original | memory | 236/272/4 | 236/272/4 | 46.48% |
| Original | defense | 211/297/4 | 267/240/5 | 47.12% |

The adapter did not improve overall performance. Leave it off by default.
A better test would condition the response on the cards, threat and available
shards, then average several plausible hidden deals per decision. These scores
apply only to compact policies, with one training seed and no search.

### Tactical curriculum

The [trainer](tactics.py) fits a small linear adjustment to the frozen compact
control policy. The adjustment scores actions using visible agent locations,
estimated shard costs and which slot is threatened. Only the active player's
observations are used. The training loss is cross-entropy on the scripted
decisions with L2 regularization. The [weights](runs/tactics/weights.json) are
optional and currently apply to greedy Python matches only.

Each puzzle starts with two agents already secured. The engine checks that
the scripted attacker can win on the selected delve when the defender passes.
In blocking puzzles it also checks that forging the obstacle prevents that
win on this line. The trainer keeps 256 successful examples per category
from starter decks. Evaluation uses 128 per category from community decks.
The deck lists differ but share cards. The generator filters for solvable
puzzles and both sets use the same templates.

| All labeled moves matched | Control | Tactical |
|---|---:|---:|
| Agent on grid | 40/128 | 128/128 |
| Known agent in Archives | 11/128 | 128/128 |
| Known agent atop Network | 11/128 | 128/128 |
| Agent behind barrier | 2/128 | 127/128 |
| Forge to stop a winning delve | 52/128 | 128/128 |

These counts measure agreement with a scripted line. They do not measure wins
against an adaptive opponent. In full games, the same weights apply at all
scores. Cost estimates omit hidden blockers, some abilities and cipher costs.
The adjustment can favor a known target even when there is a better move.

Run from `hubworld/` after the compact CPU experiment.

```bash
base=runs/control/iter0050.pt
python tactics.py "$base" /tmp/tactics.json
for opponent in control memory defense; do
    python paired.py "$base" "runs/$opponent/iter0050.pt" --tactics /tmp/tactics.json --pairs 256 --seed 4231
done
python paired.py "$base" "$base" --tactics /tmp/tactics.json --pairs 256 --seed 8173
```

Each match swaps models on 256 deals per deck group. Each row contains 1,024
games. Draws count half. The comparison with memory and defense uses the same
deal schedule as the earlier counterfactual experiment.

| Opponent | Seed | Starter W/L/D | Community W/L/D | Tactical score |
|---|---:|---|---|---:|
| control | 4231 | 272/236/4 | 276/231/5 | 53.96% |
| memory | 4231 | 247/264/1 | 234/274/4 | 47.22% |
| defense | 4231 | 220/292/0 | 277/230/5 | 48.78% |
| control | 8173 | 256/250/6 | 268/237/7 | 51.81% |

The tactical policy scored 52.88% over the two control matches combined.
Against memory and defense it improved on the original control's 46.48% and
47.12% on the same schedule, but still scored below half. Both evaluation
seeds use the same trained model. No results here measure the round 1167
model, human opponents or search play.

## Results so far

After 5.6 hours on 4 CPU cores (273 rounds, about 46,000 self-play games):

| Match | Score of the first side |
|---|---|
| Round 270 against round 145, network's first choice, 256 games | 57% |
| Round 270 against round 80, network's first choice, 256 games | 65% |
| Round 80 against round 20, network's first choice, 256 games | 68% |
| Round 80 against round 5, network's first choice, 256 games | 83% |
| Round 270 against round 145, both with search (1 deal x 250), 64 games | 63% |
| Round 260 with search against search without a network, 64 games | 95% |

A further 1.8 hours (to round 400) brought no gain: round 400 scores 41% against round 270 on first
choices (256 games) and 27-37 with search (64 games), while still scoring 57% against round 145. That
line of training is stopped; more hours of the same recipe are unlikely to
help, and the weak spot is the value estimate (error about 0.83, where 1.0 is guessing).

**Wasted delves, and the retraining that reduced them.** A person who played the round 273 model
reported that it kept delving into an Archives holding one card. Measured over 32 games of round 270
against itself (1 deal x 120): 66 of 244 Archives delves went into an empty Archives and 64 of those
achieved nothing. One cause was a memory bug: the search forgot cards it had already seen in the rival's
Archives or on top of their Network and dealt them again at random. Fixing the search alone changed
nothing (45-51 over 96 games), because the network had learned from games played with the bug. Retraining
from round 270 with the fix for 1.9 hours (`runs/fix`, to round 410) did help:

| Measure | Round 270 | Retrained round 410 |
|---|---|---|
| Archives delves into an empty Archives (32 self-play games) | 66 of 244 | 10 of 206 |
| Archives delves into a one-card Archives | 51 | 17 |
| Head to head, network's first choice, 256 games | | 53.5% for round 410 |
| Head to head, both with search (1 deal x 250), 160 games | | 86-74 for round 410 |

The strength gain is small and within what chance could produce; the drop in wasted delves is clear.
**Value that sees the whole deal (`--oracle`, `runs/oracle`).** In a search every position is one complete
deal, so the value can be given every card where it really is, hidden or not; the policy still gets only
what the player sees (the idea of perfect-information distillation, as in PerfectDou and Suphx). The value
gets these cards per zone (Council, face-up and face-down grid, Archives, top of the Network, for both
players) squeezed to 8 numbers per zone, which was enough to avoid the memorising seen with full card
inputs. Trained for 1.9 hours from round 410 (to round 515):

| Measure | Round 410 | Round 515, value sees the deal |
|---|---|---|
| Value error on new positions (1.0 is guessing) | 0.88 | 0.79 |
| Head to head, network's first choice, 256 games | | 72% for round 515 |
| Head to head, both with search (1 deal x 250), 160 games | | 118-42 for round 515 |
| Archives delves into an empty Archives (32 self-play games) | 10 of 206 | 33 of 145 |

A second 1.9 hours (to round 615) added little: 52% against round 515 on first choices (256 games) and
89-71 with search (160 games), with the value error level at about 0.78. The page uses the round 615 model.

Delves into an empty Archives came partly back (43 in 32 self-play games at round 615). Looked at one by
one, they are filler rather than a misjudgement: the search rates the delve on average 0.01 below its best
alternative, gives it only 31% of the visits, and the side making it is ahead (average value +0.28).
36 of the 43 achieved nothing. The search has no reason to prefer a useful action when it thinks all
options are about equal.

**The whole set (`runs/full`).** The other 76 cards were added to the engine, and training went on from
the round 615 weights (`--init`): the network has one table row per card, so everything learned about the
88 starter cards is kept and only the rows of the new cards start empty. Each self-play game draws both
decks from a mix: 60% the 20 tournament and community decks published on Aidalon Online
(`data/community.json`; 141 of the 164 cards), 15% the starter decks, 25% random legal decks so that the
remaining cards are also played. After 1.9 hours (to round 705), against round 615:

| Decks | Network's first choice, 256 games | Both with search (1 deal x 250) |
|---|---|---|
| Tournament and community decks | 81% for round 705 (207-49) | 79-17 over 96 games |
| Starter decks | 52% (133-123) | 38-26 over 64 games |

So the new cards are learned without losing the starter decks. A second 1.9 hours (to round 815) gave
60.5% against round 705 on first choices (155-101, all decks) and 64-64 with search (128 games).

**A person's report, and a look-ahead value target (`--td-mix 0.5`, `runs/td`).** A person beat round 815
3-0 without trouble and noted pointless Network delves, agents left alone and unused instant windows.
Measured over 48 self-play games (1 deal x 250): 43% of Network delves achieve nothing, an affordable
barrier is declined in 34% of cases, and a defender with an ability or card available uses one in 8% of
windows. Thinking longer helps little (1,000 simulations against 250: 37-27; 4 deals against 1: 32-32),
and the value picks the eventual winner only slightly more often than a count of secured agents.
Since then half of the value target is the search's own estimate over the following choices (a
lambda-return, 0.985 per choice) instead of the bare result. After 1.9 hours (to round 910), against
round 815: 56% on first choices (144-111-1) and 74-54 with search (128 games). There was no control run
with the old target, and the reported behaviours did not change (Network delves achieving nothing: 54%;
barriers declined: 31%). The page used the round 910 model until round 1167 below.

**Value inputs per grid slot (`--slots`, `runs/slots`).** The value had each slot's barrier and costs but not
the kind of card in it. Given the true kind (agent, obstacle, source), face-down flag, barrier and costs per
slot, and trained 1.9 hours from round 910 (to round 1000): 51% on first choices (130-126) and 66-62 with
search (128 games) against round 910, and the reported behaviours unchanged. No gain.

**Actor-critic without search (`ppo.py`, `runs/ppo`).** Since neither better targets nor better inputs for
the value changed how the model plays, the next attempt changes the method: the policy plays whole games by
itself (about 40,000 an hour instead of 8,500), and choices are reinforced by how the game went on compared
with the value's expectation (PPO with a critic that sees the hidden cards), with 30% of the games against
earlier snapshots. Trained 1.9 hours from round 1000 (to round 1167, about 77,000 games):

| Round 1167 against round 910 | Result |
|---|---|
| First choices, 256 games, all decks | 76% (195-61) |
| Both with search (1 deal x 250), 128 games | 77% (98-30) |

Behaviour in 48 self-play games with search (round 815 / 910 / 1000 figures in brackets): Network delves
that achieve nothing 37% (43-57%); affordable barrier declined 17% (31-38%); defender uses an available
ability or card in 3% of windows (3-8%, unchanged). The policy's entropy fell from 0.95 to 0.37 over the
block and was still falling, so it is narrowing; whether that is skill or over-commitment to lines that
beat its own past selves is not known, and it has not been measured against people. The page uses the
round 1167 model.

It has not been measured against people beyond that, and the search
without a network is itself a weak player, so none of this says how strong the bot is in absolute terms.

**Search depth.** Up to round 145 training searched 2 deals of the hidden cards with 100 simulations
each, and progress stalled. Round 145 with search against its own first choice (64 games; 128 for the
first row):

| Search | Score |
|---|---|
| 2 deals x 60 | 54% |
| 8 deals x 50 | 58% |
| 1 deal x 400 | 72% |
| 4 deals x 200 | 72% |

Depth per deal is what helps, more deals do not. Since round 145 training searches 1 deal x 400 on 7% of
the choices (the rest get 10 simulations and are not used as policy targets).

## Layout

| Path | What |
|---|---|
| `data/cards.json`, `data/starters.json`, `data/community.json` | Card data, the four starter decks and 20 tournament and community decks (text only) |
| `hub/core.h` | Game state, turn structure, delves, reaction windows |
| `hub/effects.h` | The abilities of the 164 cards |
| `hub/cards_gen.h` | Card numbers generated from `data/cards.json` by `hub/gen_cards.py` |
| `hub/native.cpp` | C interface, a consistency check and a random-game fuzzer |
| `hub/search.h` | What a player sees (network inputs), re-dealing hidden cards, tree search |
| `hub/engine.py` | Python wrapper (builds `libhub.so` on first use) |
| `hub/model.py` | Policy/value network |
| `hub/arena.py` | Matches between players (network, search without a network, random) |
| `train.py` | Self-play training |
| `tests/test_engine.py` | 47 rule and card checks |
| `web/` | WebAssembly build of the engine and the page (`python web/build.py` writes `web/dist/`) |

The core uses no standard library, so the same code also compiles to WebAssembly for a browser page.

```bash
python tests/test_engine.py
python train.py --run runs/full --oracle --hours 2        # resumes from runs/full
```

## How the bot works

- **Hidden cards.** A player does not see the rival's Council, Network, Archives or face-down grid cards, nor
  the order of their own Network. Before each search those cards are dealt again at random (a face-down grid
  card is never a moment), the search runs on that deal, and the results of several deals are added up.
- **Network.** A position is a list of about 150 active inputs out of 5,276 (what is asked, legal choices,
  both grids card by card, counts per card for each pile, the rival's unseen cards as one pool). The first
  layer sums one table row per input; a residual MLP gives a policy over 241 choices.
- **Value.** The estimate of who wins comes from a separate small network that sees only card-free inputs
  (counts, scores, slot flags; 222 numbers). With card inputs the value learned to recognise a game by
  its cards instead of judging the position: low error on trained positions, guessing on fresh ones. It
  also predicts the final difference in secured agents; search uses 0.75 x win + 0.25 x margin.
- **Training.** Each self-play game draws both decks and the first player at random, so one network plays
  every deck against every deck.
- **New cards.** A new card needs its rules in the engine and one more table row; training then continues
  from the existing weights. Only a new kind of question to the player needs new inputs or outputs.

## How the game is run

The game is a stack of frames (game, round, action, delve, engagement, effect, ...). The engine advances
until a player has a real choice, then stops; forced choices with one option are taken automatically.
Things that happen (a card forged, staged, played, leaving the grid) are queued as events and open
reaction windows before the next step.

Self-play games take about 10 rounds and 490 choices.

## Simplifications

- Both decklists are known to both players (hidden: order of the Networks, cards in hand, face-down cards).
- The "unique" rule is not enforced (the card data has no field for it).
- Optional abilities that cost nothing always resolve.
- Instant windows are skipped for a player with no legal instant.
- Before an action only the acting player gets an instant window (both players get one before refresh).
  During a delve there is no window and no "continue?" question at an empty slot.
- A card reacts at most once to the same trigger, and a game is a draw after 2,500 choices.
- Dodge can only be played by the engaging player; Proper Procedures only by the defender.
- A mulligan is chosen card by card.
- A game is a draw after 40 rounds, or if both Networks run out at the same refresh.
- Compliance Officer: the engaging player builds one pile card by card; the rest is the other pile.
- Sweeping Scavenger's cipher takes the first card of the highest cost. SRS Recursive Services' cipher
  shows three cards picked automatically, and Public Appearance an agent picked automatically.
- Forced Liquidation is played in the approach window.
- The Prime Assembly sets the card it looked at aside until the choice is made.

## Sources

Rules: the official rulebook (Earthborne Games). Card data, starter decklists and the tournament and community decks: Aidalon Online
(aidalononline.com), used with the permission its owner gave.

Card images are not in this repository. `python web/fetch_art.py cards_api.json` fetches the images of the
cards into `web/art/` (git-ignored), and `web/build.py` then embeds them in the page; without
them the page is text only. The artwork belongs to Earthborne Games and the illustrators and may only be
used with permission.
