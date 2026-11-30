# Fearless Draft Lab

**Draft scouting and Fearless series planning for League of Legends coaching staff.**
Built for the Cloud9 x JetBrains *Sky's The Limit* Hackathon 2026, Category 2 (LoL): Macro Scouting & Draft Management.

Live demo (synthetic data, fictional teams): https://softkleenex.github.io/fearless-draft-lab/

Pre-match draft prep usually lives in spreadsheets: one tab of opponent picks, one of bans, one of "what they did last series". Under Fearless Draft that falls apart, because every game of a series changes which champions are still available. Fearless Draft Lab reads the official GRID event feeds and turns them into three things a coach can use the night before a match:

1. **Scout**: the opponent's repeated pick and ban habits as plain sentences with the evidence behind each one (n games out of N). Examples: "picks X in 35% of games, winning 67%", "spends a phase-1 ban on Y in 50% of games". It also shows how their win rate and champion pool change from game 1 to games 3-5 of a Fearless series, and macro context (first-blood side of the map, first dragon, void grubs) for jungle and support decisions.
2. **Draft Board**: a full 20-step tournament draft simulator that tracks a whole Best-of-1/3/5 series under **hard** Fearless (picks are burned for both teams), **soft** Fearless (only your own picks), or a normal draft. At every step it either:
   - recommends bans and picks for your team, with each score split into its parts (comfort, form, league strength, matchup, synergy, and a Fearless *deny* value), or
   - predicts the opponent's next action from their history, so you can record what they actually did with one click.
3. **Live win probability**: an Elo + draft logistic model updates after every pick, and its held-out accuracy is shown openly on the *Method & Data* tab.

Every recommendation names the sample it is based on. Nothing is hidden behind a chat box.

## Quick start (no data needed)

Requirements: Python 3.14+ (the standard library reads `.zst` directly) or Python 3.10-3.13 with `pip install zstandard`. The app itself has no dependencies.

```bash
python -m draftlab mock                   # synthetic GRID-format data in .mock-data/ (fictional teams)
python -m draftlab build --data .mock-data --our-team Nimbus
python -m draftlab serve                  # http://127.0.0.1:8000
```

Without a built pack, the web app falls back to `web/data/demo-pack.json` (synthetic).

## Using the official GRID data

The hackathon data lives in the official starter repository and is licensed to registered participants only. **It is never copied into this repository.** Clone it *next to* this project:

```
hackathon/
├── stl-hackathon-2026-grid-starter/   <- official data (git clone, never commit)
└── fearless-draft-lab/                <- this repo
```

```bash
git clone --filter=blob:none --sparse https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git ../stl-hackathon-2026-grid-starter
git -C ../stl-hackathon-2026-grid-starter sparse-checkout set lol meta
python -m draftlab inspect                # event types + keys-only shapes of one series
python -m draftlab build                  # reads $STL_DATA_DIR or ../stl-hackathon-2026-grid-starter
python -m draftlab serve
```

`build` picks *Cloud9* as "your team" by default (`--our-team` to change). It writes `web/data/pack.json`, which is git-ignored because it contains per-team drafts derived from the licensed data. Use `--limit N` to parse only the N most recent series.

## How it works

```
GRID series feeds (.jsonl.zst) + meta/*.csv
        │  draftlab/grid.py    stream envelopes; draft order from draftActions
        │                      (fallback: team-picked/banned-character events);
        │                      objectives, first blood + map side per game
        ▼
draftlab/stats.py   team tendencies, Fearless game-number splits, champion,
                    synergy and matchup tables, Elo, insight cards, and a
                    logistic win model with a chronological held-out evaluation
        ▼
web/data/pack.json  ──►  web/engine.js  (pure ES module: Fearless rules, role fit,
                                         ban/pick scoring, opponent prediction,
                                         win probability)
                         web/app.js     (Scout / Draft Board / Method views)
```

See [docs/METHODOLOGY.md](docs/METHODOLOGY.md) for the scoring formulas and the evaluation.

## Tests

```bash
python -m unittest discover -s tests -t .   # pipeline on freshly generated synthetic data
node --test web/tests/*.test.mjs            # draft engine: Fearless rules, roles, recommendations, model
```

GitHub Actions runs both suites on every push and then deploys `web/` (with only the synthetic demo pack) to GitHub Pages.

## Data, trademarks and licence

- Source code: MIT (see [LICENSE](LICENSE)).
- Match data provided by GRID. GRID feeds © GRID eSports GmbH and Riot Games, Inc.; starter metadata © Cloud9 Esports, Inc. They are used locally under the hackathon data licence and are not redistributed here.
- The demo pack and `draftlab/mock.py` contain only synthetic data with fictional teams and players.
- Champion names identify game characters. The app uses no Riot artwork: champion tiles are generated initials.
- Fearless Draft Lab is an independent project and is not endorsed by Riot Games or Cloud9. League of Legends is a trademark of Riot Games, Inc.
