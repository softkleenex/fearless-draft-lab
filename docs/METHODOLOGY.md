# Methodology

## Problem

A head coach preparing for a Best-of-5 under hard Fearless Draft has to answer two kinds of question at once:

- **Scouting**: what does this opponent repeat? Which picks and bans come back every series, and how does their draft change once their game-1 comfort picks are burned?
- **Series planning**: given what has already been played in this series, what should we ban and pick *now*, and which champions should we save for later games?

Spreadsheets handle the first question badly and the second not at all, because Fearless availability changes after every game. Fearless Draft Lab handles both from the same data.

## Data pipeline (`draftlab/grid.py`)

- Index first: `meta/games.csv` gives winner, sides and patch, and `meta/rosters.csv` gives the champion played by each player in each game, all without opening a feed.
- Each series feed (`lol/events_{id}_grid.jsonl.zst`) is streamed line by line and never fully decompressed to disk:
  - **Draft order** comes from `draftActions` in game state (ordered by `sequenceNumber`). If a feed carries only `team-picked-character` / `team-banned-character` events, the parser rebuilds the order from those events. A test covers this fallback.
  - **Rolled-back games** (`series-!started-game`) are dropped. Only the first feed session is used, as the starter README advises.
  - **Macro context**: first blood (with map side taken from the victim's position: top side, river/mid, bot side), first dragon and its game time, void grubs, heralds, barons and first tower. Objectives are credited to a team through the roster table.
- Series that GRID marked invalid (`session_valid = false`) or games without a winner are excluded.

## Scouting statistics (`draftlab/stats.py`)

For every team the pack stores pick counts with wins, picks split by game number (game 1 vs games 3-5), phase-1 picks, blue-side first picks, bans made (all and phase 1), bans received, and the team's results when each champion was banned against them. It also stores side win rates, role usage (roles are inferred by fitting each lineup's five champions to five distinct roles) and macro rates.

**Insight cards** are generated only when the sample supports them, and every card carries `n of N`:

| Card | Rule |
|---|---|
| Comfort pick | top-3 picks with at least 3 games |
| First-pick habit | the most common blue-side first pick, if it covers at least 25% of at least 4 drafts |
| Ban habit | phase-1 bans used in at least 3 games |
| How to win | a champion they win with clearly more often than when it is banned against them (gap of at least 10 points, at least 3 games each way, ranked by gap × √n) |
| Fearless depth | game-1 win rate vs games 3-5 win rate |
| Fearless pool shift | game-1 priorities vs champions that appear only in games 3-5 |
| Macro context | first-blood map side (shown only if one side has at least 50% of at least 4 first bloods), first dragon rate, grubs per game |
| Side preference | blue vs red win-rate gap of at least 15 points with at least 4 games per side |

## Draft engine (`web/engine.js`)

**Fearless availability.** `hard`: any champion picked by either team in an earlier game of the series is locked for both teams. `soft`: each team cannot repeat its own picks. `off`: normal tournament draft. Bans never lock anything. The 20-step order (6 bans, 6 picks, 4 bans, 4 picks) comes from the pack, so Python and JavaScript share one definition.

**Role fit.** A candidate champion is offered only if adding it does not push any champion into an off-role, using the same lineup-fitting cost model as the pipeline.

**Opponent pick probability**

```
p(team plays c) = (n_c + α · leagueRate_c) / (games + α),   α = 6
games 3-5:      0.5 · p + 0.5 · p_late   (p_late uses only their games 3-5)
```

**Ban score** = `p(opponent plays c) × (1 + 2.5 × max(lift, 0)) + 0.08 × max(strength_c, 0)`.
Here `lift` is the opponent's smoothed win rate on c minus their overall win rate (prior of 12 games), and `strength_c` is the champion's league win rate as shrunk log-odds.

**Pick score** = `2.0·comfort + 1.2·form + 0.6·strength + 0.8·counter + 0.5·synergy + 0.8·deny`

- `comfort`: your team's pick probability for c (same smoothing as above)
- `form`: your smoothed win-rate lift on c
- `counter`: mean log-odds of c against each champion the opponent has already locked this game (pairs with fewer than 2 games are ignored; prior of 16 games)
- `synergy`: mean log-odds of c together with your locked picks
- `deny`: the opponent's pick probability for c. In hard Fearless it is multiplied by `1 + 0.3 × games left`, because picking a champion removes it from them for the rest of the series.

The card also warns when a pick **burns** one of your own core champions for later games.

**Opponent prediction** normalises their pick probabilities over legal, role-fitting champions. For bans it mixes their ban habits (60%) with your own pick probabilities (40%).

## Win-probability model

```
P(blue wins) = σ(b0 + wElo · (Elo_blue − Elo_red)/400 + wDraft · (Σ s_blue − Σ s_red))
s_c = logit((wins_c + 6) / (games_c + 12))
```

- Elo is updated game by game in chronological order (K = 24). Each game uses its pre-game ratings.
- Training uses leave-one-out champion strengths, so a game never sees its own result.
- **Evaluation**: chronological 80/20 split. Champion strengths for test games are computed from training games only. The *Method & Data* tab reports log loss and accuracy against a base-rate baseline and an Elo-only model.
- During a draft, the probability is recomputed after every pick, and the sparkline shows how it moved.

## Results on the official GRID data

Built from the Sky's The Limit 2026 starter repository (LCK, LEC, LTA and LCS, 2025-2026):

- **1,697 valid games in 728 series, 44 teams.** 1,684 games (99.2%) have the full 20-step draft order. The rest are drafts with missing bans in the feed.
- Draft picks parsed from the feed match `meta/rosters.csv` in **100%** of games. First blood, first dragon and first tower are each credited to exactly one team in every game.
- **Every multi-game series in the data (556) follows hard Fearless**: no champion is ever picked twice in a series, by either team. That is why `hard` is the default mode.
- **Win model** on a chronological hold-out (train 1,357 / test 340 games):

| Model | Log loss | Accuracy |
|---|---|---|
| Training base rate | 0.689 | - |
| Elo only | 0.636 | 63.8% |
| Elo + draft | **0.635** | **65.6%** |

The draft term adds a small but consistent edge over Elo. Team strength dominates single-game outcomes, which is why the app shows probabilities alongside the evidence, not as verdicts.

### Feed format notes (learned from the real data)
- A partial `seriesState` carries only the newest entry of `draftActions`, so actions are merged by `sequenceNumber`.
- Drakes are typed per element (`player-completed-slayMountainDrake`, `...OceanDrake`, `...ElderDragon`, ...).
- Towers appear both as `*-destroyed-tower` and `*-completed-destroyTower`, and minion-taken towers are credited to the team (`team-destroyed-tower`). Only the `destroyed` events are counted.
- Player positions are at `state.game.position`, and team ids at `state.teamId`.
The synthetic generator emits the same shapes, so the test suite covers these paths without shipping licensed data.

## Limits

- Data spans two seasons and several patches. Tendencies are not yet weighted by recency or patch.
- Matchup and synergy tables are lane-agnostic and sparse. They are shrunk heavily and only nudge the score.
- Sample sizes for a single opponent are small (often 60-150 games), so every number in the UI is shown with its sample.
- The public demo uses synthetic data: the hackathon data licence allows showing results to judges and in demos, but not making the data, or packs derived from it, publicly available.
