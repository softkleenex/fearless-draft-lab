"""Synthetic GRID-format League data with fictional teams and players.

Writes the same layout as the official starter repo (lol/series.csv, zstd
JSON-lines event feeds, meta/*.csv) so the whole pipeline and UI can be run
and tested without the licensed data. Nothing here is real match data.
"""

from __future__ import annotations

import csv
import json
import math
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .champion_roles import CHAMPION_ROLES, ROLES
from .draft_rules import DRAFT_ORDER

TEAMS = [
    # name, league
    ("Nimbus", "North"), ("Harbor Wolves", "North"), ("Iron Lanterns", "North"),
    ("Velvet Comets", "North"), ("Granite Owls", "North"), ("Solar Tide", "North"),
    ("Paper Tigers", "South"), ("Cobalt Ravens", "South"), ("Quiet Storm", "South"),
    ("Red Lotus", "South"),
]
PATCHES = ["26.1", "26.2", "26.3", "26.4"]
SYLLABLES = ["ka", "zu", "mi", "ro", "ven", "tax", "lo", "rix", "sha", "dee", "no", "kai", "bel", "tor"]


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def _weighted(rng: random.Random, items: list, weights: list[float]):
    total = sum(weights)
    r = rng.random() * total
    for item, w in zip(items, weights):
        r -= w
        if r <= 0:
            return item
    return items[-1]


class _World:
    def __init__(self, seed: int):
        self.rng = rng = random.Random(seed)
        self.champs = sorted(CHAMPION_ROLES)
        self.champ_id = {c: str(100 + i) for i, c in enumerate(self.champs)}
        self.by_role = {r: [c for c in self.champs if r in CHAMPION_ROLES[c]] for r in ROLES}
        self.meta = {p: {} for p in PATCHES}
        base = {c: rng.gauss(0, 0.22) for c in self.champs}
        for p in PATCHES:
            for c in self.champs:
                base[c] += rng.gauss(0, 0.08)
                self.meta[p][c] = base[c]
        self.teams = []
        used_names = set()
        for i, (name, league) in enumerate(TEAMS):
            players = []
            for role in ROLES:
                while True:
                    ign = "".join(rng.choice(SYLLABLES) for _ in range(2)).capitalize()
                    if ign not in used_names:
                        used_names.add(ign)
                        break
                pool = rng.sample(self.by_role[role], k=min(len(self.by_role[role]), rng.randint(5, 8)))
                comfort = {c: 1.0 / (k + 1) ** 0.9 for k, c in enumerate(pool)}
                players.append({"id": str(9000 + i * 10 + len(players)), "name": ign, "role": role,
                                "comfort": comfort})
            signature_bans = rng.sample(self.champs, 3)
            self.teams.append({
                "id": str(500 + i), "name": name, "league": league,
                "strength": rng.gauss(0, 0.45), "players": players,
                "signature_bans": signature_bans,
                "style": {"botside": rng.uniform(0.25, 0.8), "dragon": rng.uniform(0.3, 0.75),
                          "grubs": rng.uniform(0.3, 0.8), "tempo": rng.uniform(0.8, 1.25)},
            })


def _simulate_draft(w: _World, blue: dict, red: dict, patch: str, locked: set[str], rng: random.Random):
    taken: set[str] = set()
    filled = {blue["id"]: {}, red["id"]: {}}
    actions = []
    for step in DRAFT_ORDER:
        team, opp = (blue, red) if step["side"] == "blue" else (red, blue)
        if step["type"] == "ban":
            cands, weights = [], []
            open_opp_roles = [p for p in opp["players"] if p["role"] not in filled[opp["id"]]]
            for p in open_opp_roles:
                for c, cf in p["comfort"].items():
                    if c in taken or c in locked:
                        continue
                    cands.append(c)
                    weights.append(cf * math.exp(3 * w.meta[patch][c]))
            for c in team["signature_bans"]:
                if c not in taken and c not in locked:
                    cands.append(c)
                    weights.append(1.6)
            champ = _weighted(rng, cands, [x ** 2 for x in weights]) if cands else None
        else:
            cands, weights, roles = [], [], []
            for p in team["players"]:
                if p["role"] in filled[team["id"]]:
                    continue
                pool = dict(p["comfort"])
                if rng.random() < 0.15:  # occasional pocket pick from the role's meta
                    for c in w.by_role[p["role"]]:
                        pool.setdefault(c, 0.08)
                for c, cf in pool.items():
                    if c in taken or c in locked:
                        continue
                    cands.append(c)
                    weights.append(cf * math.exp(3 * w.meta[patch][c]))
                    roles.append(p["role"])
            idx = _weighted(rng, list(range(len(cands))), [x ** 2 for x in weights]) if cands else None
            champ = cands[idx] if idx is not None else None
            if champ:
                filled[team["id"]][roles[idx]] = champ
        if champ is None:  # extremely deep fearless series: fall back to anything free
            free = [c for c in w.champs if c not in taken and c not in locked]
            champ = rng.choice(free)
            if step["type"] == "pick":
                role = next(r for r in ROLES if r not in filled[team["id"]])
                filled[team["id"]][role] = champ
        taken.add(champ)
        actions.append({"type": step["type"], "team": team["id"], "champ": champ})
    return actions, filled


class _Feed:
    def __init__(self, series_id: str):
        self.series_id = series_id
        self.lines: list[dict] = []
        self.seq = 0

    def emit(self, at: datetime, events: list[dict]):
        self.seq += 1
        self.lines.append({
            "id": str(uuid.uuid4()), "correlationId": str(uuid.uuid4()),
            "occurredAt": at.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "seriesId": self.series_id, "sequenceNumber": self.seq, "events": events,
        })


def _event(actor: dict, action: str, target: dict, series_state: dict, full: bool = False) -> dict:
    return {
        "id": str(uuid.uuid4()), "type": f"{actor['type']}-{action}-{target['type']}",
        "actor": actor, "action": action, "target": target,
        "seriesState": series_state, "seriesStateDelta": {}, "includesFullState": full,
    }


def _play_series(w: _World, feed: _Feed, a: dict, b: dict, best_of: int, start: datetime,
                 rng: random.Random, patch: str):
    games_out, roster_rows = [], []
    locked: set[str] = set()
    wins = {a["id"]: 0, b["id"]: 0}
    series_ref = {"type": "series", "id": feed.series_id}
    feed.emit(start, [_event({"type": "grid", "id": "grid"}, "started", {"type": "feed", "id": feed.series_id},
                             {"id": feed.series_id, "games": [], "started": False}, full=True)])
    t = start
    game_number = 0
    blue, red = (a, b) if rng.random() < 0.5 else (b, a)
    while max(wins.values()) < best_of // 2 + 1:
        game_number += 1
        gid = str(uuid.uuid4())
        game_ref = {"type": "game", "id": gid}
        t += timedelta(minutes=10)
        feed.emit(t, [_event(series_ref, "started", game_ref, {
            "id": feed.series_id, "games": [{"id": gid, "sequenceNumber": game_number, "started": True,
                                              "teams": [{"id": blue["id"], "name": blue["name"], "side": "blue"},
                                                        {"id": red["id"], "name": red["name"], "side": "red"}]}]},
            full=True)])

        actions, filled = _simulate_draft(w, blue, red, patch, locked, rng)
        draft_state = []
        for i, act in enumerate(actions):
            t += timedelta(seconds=25)
            draft_state.append({"id": str(uuid.uuid4()), "type": act["type"], "sequenceNumber": i + 1,
                                "drafter": {"id": act["team"], "type": "team"},
                                "draftable": {"id": w.champ_id[act["champ"]], "type": "character",
                                              "name": act["champ"]}})
            action = "picked" if act["type"] == "pick" else "banned"
            feed.emit(t, [_event({"type": "team", "id": act["team"]}, action,
                                 {"type": "character", "id": w.champ_id[act["champ"]],
                                  "state": {"id": w.champ_id[act["champ"]], "name": act["champ"]}},
                                 {"id": feed.series_id, "games": [{"id": gid, "draftActions": [draft_state[-1]]}]})])
        locked |= {x["champ"] for x in actions if x["type"] == "pick"}

        # outcome: team strength + champion meta + player comfort + small blue-side edge
        def draft_power(team):
            total = team["strength"]
            for p in team["players"]:
                c = filled[team["id"]][p["role"]]
                total += 1.2 * w.meta[patch][c] + 0.35 * p["comfort"].get(c, 0.0)
            return total
        p_blue = _sigmoid(draft_power(blue) - draft_power(red) + 0.12)
        winner, loser = (blue, red) if rng.random() < p_blue else (red, blue)

        # macro: objectives with team styles
        game_start = t + timedelta(minutes=2)
        timeline = []

        def credit(team, role="jungle"):
            return next(p for p in team["players"] if p["role"] == role)

        fb_team = blue if rng.random() < 0.5 + 0.15 * (blue["style"]["tempo"] - red["style"]["tempo"]) else red
        fb_victim_team = red if fb_team is blue else blue
        side = "bot" if rng.random() < fb_team["style"]["botside"] else rng.choice(["top", "mid"])
        pos = {"bot": (11000 + rng.uniform(-1500, 1500), 2500 + rng.uniform(-1200, 1200)),
               "top": (2500 + rng.uniform(-1200, 1200), 11500 + rng.uniform(-1500, 1500)),
               "mid": (7300 + rng.uniform(-900, 900), 7300 + rng.uniform(-900, 900))}[side]
        timeline.append((rng.uniform(150, 420) / fb_team["style"]["tempo"], "kill", fb_team, fb_victim_team, pos))
        grub_team = blue if rng.random() < blue["style"]["grubs"] / (blue["style"]["grubs"] + red["style"]["grubs"]) else red
        for k in range(3):
            timeline.append((rng.uniform(330, 420) + k * 4, "grub", grub_team, None, None))
        for k in range(rng.randint(2, 5)):
            d_team = blue if rng.random() < blue["style"]["dragon"] / (blue["style"]["dragon"] + red["style"]["dragon"]) else red
            if k > 0 and rng.random() < 0.55:
                d_team = winner
            timeline.append((rng.uniform(300, 540) + k * 330, "dragon", d_team, None, None))
        timeline.append((rng.uniform(870, 960), "herald", winner if rng.random() < 0.6 else loser, None, None))
        ft_team = winner if rng.random() < 0.65 else loser
        timeline.append((rng.uniform(560, 900), "tower", ft_team, None, None))
        game_len = rng.uniform(1600, 2300)
        if game_len > 1500:
            timeline.append((rng.uniform(1300, game_len - 60), "baron", winner, None, None))
        for k in range(rng.randint(8, 20)):
            killer = winner if rng.random() < 0.62 else loser
            victim = loser if killer is winner else winner
            timeline.append((rng.uniform(450, game_len), "kill", killer, victim,
                             (rng.uniform(500, 14000), rng.uniform(500, 14000))))
        timeline.sort(key=lambda x: x[0])

        type_action = {"grub": "slayVoidGrub", "herald": "slayRiftHerald", "baron": "slayBaron"}
        drakes = ["slayMountainDrake", "slayOceanDrake", "slayInfernalDrake", "slayCloudDrake", "slayHextechDrake",
                  "slayChemtechDrake"]
        for sec, kind, team, victim_team, pos in timeline:
            at = game_start + timedelta(seconds=sec)
            state = {"id": feed.series_id, "games": [{"id": gid, "clock": {"currentSeconds": round(sec, 1)}}]}
            if kind == "kill":
                killer = rng.choice(team["players"])
                victim = rng.choice(victim_team["players"])
                tgt = {"type": "player", "id": victim["id"],
                       "state": {"id": victim["id"], "name": victim["name"], "teamId": victim_team["id"],
                                 "game": {"id": gid, "position": {"x": round(pos[0]), "y": round(pos[1])}}}}
                feed.emit(at, [_event({"type": "player", "id": killer["id"],
                                       "state": {"id": killer["id"], "teamId": team["id"]}},
                                      "killed", tgt, state)])
            elif kind == "tower":
                if rng.random() < 0.2:  # minion-taken towers are credited to the team
                    feed.emit(at, [_event({"type": "team", "id": team["id"]}, "destroyed",
                                          {"type": "tower", "id": str(uuid.uuid4())}, state)])
                else:
                    p = credit(team, rng.choice(["top", "mid", "bot"]))
                    feed.emit(at, [_event({"type": "player", "id": p["id"]}, "destroyed",
                                          {"type": "tower", "id": str(uuid.uuid4())}, state)])
                    feed.emit(at, [_event({"type": "player", "id": p["id"]}, "completed",
                                          {"type": "destroyTower", "id": str(uuid.uuid4())}, state)])
            elif kind == "dragon":
                p = credit(team)
                feed.emit(at, [_event({"type": "player", "id": p["id"]}, "completed",
                                      {"type": rng.choice(drakes), "id": str(uuid.uuid4())}, state)])
            else:
                p = credit(team)
                feed.emit(at, [_event({"type": "player", "id": p["id"]}, "completed",
                                      {"type": type_action[kind], "id": str(uuid.uuid4())}, state)])

        t = game_start + timedelta(seconds=game_len)
        wins[winner["id"]] += 1
        feed.emit(t, [_event({"type": "team", "id": winner["id"]}, "won", game_ref,
                             {"id": feed.series_id, "games": [{"id": gid, "finished": True}]})])
        games_out.append({
            "series_id": feed.series_id, "game_id": gid, "game_number": game_number, "map": "Summoner's Rift",
            "patch": patch, "started_at": game_start.isoformat().replace("+00:00", "Z"), "finished": "true",
            "winner_team_id": winner["id"],
            "team1_id": blue["id"], "team1_name": blue["name"], "team1_side": "blue",
            "team1_score": int(winner is blue), "team2_id": red["id"], "team2_name": red["name"],
            "team2_side": "red", "team2_score": int(winner is red), "session": 1, "session_valid": "true",
        })
        for team in (blue, red):
            for p in team["players"]:
                c = filled[team["id"]][p["role"]]
                roster_rows.append({"series_id": feed.series_id, "game_id": gid, "game_number": game_number,
                                    "team_id": team["id"], "team_name": team["name"],
                                    "side": "blue" if team is blue else "red", "player_id": p["id"],
                                    "player_name": p["name"], "character_id": w.champ_id[c], "character_name": c,
                                    "participation_status": "active", "session": 1})
        # the loser of the previous game chooses side; usually blue
        blue, red = (loser, winner) if rng.random() < 0.75 else (winner, loser)

    series_winner = max(wins, key=wins.get)
    feed.emit(t + timedelta(seconds=5), [_event({"type": "team", "id": series_winner}, "won", series_ref,
                                                {"id": feed.series_id, "finished": True, "valid": True})])
    feed.emit(t + timedelta(seconds=10), [_event({"type": "grid", "id": "grid"}, "ended",
                                                 {"type": "feed", "id": feed.series_id},
                                                 {"id": feed.series_id}, full=False)])
    return games_out, roster_rows, t


def _write_csv(path: Path, rows: list[dict], columns: list[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        wr.writeheader()
        for r in rows:
            wr.writerow(r)


def _write_feed(path: Path, lines: list[dict]):
    text = "".join(json.dumps(x, separators=(",", ":")) + "\n" for x in lines)
    try:
        from compression import zstd
        path.write_bytes(zstd.compress(text.encode("utf-8")))
        return path
    except ImportError:
        plain = path.with_suffix("")  # .jsonl
        plain.write_text(text, encoding="utf-8")
        return plain


def generate(out: Path, seed: int = 7, splits: int = 2) -> dict:
    """Generate a mock data directory. Returns a small summary."""
    w = _World(seed)
    rng = w.rng
    (out / "lol").mkdir(parents=True, exist_ok=True)
    series_rows, games_rows, roster_rows = [], [], []
    start = datetime(2026, 1, 10, 17, 0, tzinfo=timezone.utc)
    sid = 3000000
    leagues = sorted({t["league"] for t in w.teams})
    patch_i = 0
    for split in range(splits):
        for league in leagues:
            teams = [t for t in w.teams if t["league"] == league]
            event = f"Mock League {league} - Split {split + 1} 2026"
            matchups = [(x, y) for i, x in enumerate(teams) for y in teams[i + 1:]]
            matchups += [(y, x) for x, y in matchups]  # double round robin
            rng.shuffle(matchups)
            for k, (x, y) in enumerate(matchups):
                patch = PATCHES[min(len(PATCHES) - 1, patch_i + k * 2 // len(matchups))]
                sid += 1
                when = start + timedelta(days=k // 3, hours=3 * (k % 3))
                feed = _Feed(str(sid))
                g, r, _ = _play_series(w, feed, x, y, 3, when, rng, patch)
                path = _write_feed(out / "lol" / f"events_{sid}_grid.jsonl.zst", feed.lines)
                series_rows.append({"series_id": sid, "event": event, "stage": "Regular Season",
                                    "scheduled_start": when.isoformat().replace("+00:00", "Z"),
                                    "teams": f"{x['name']} vs {y['name']}",
                                    "file": f"lol/{path.name}", "ability_supplement": ""})
                games_rows += g
                roster_rows += r
            # playoffs: top 4 by series wins play Bo5 semis + final
            wins = {t["id"]: 0 for t in teams}
            for gr in games_rows:
                if gr["winner_team_id"] in wins:
                    wins[gr["winner_team_id"]] += 1
            seeds = sorted(teams, key=lambda t: -wins[t["id"]])[:4]
            pday = start + timedelta(days=len(matchups) // 3 + 2)
            finals = []
            for x, y in ((seeds[0], seeds[3]), (seeds[1], seeds[2])):
                sid += 1
                feed = _Feed(str(sid))
                g, r, _ = _play_series(w, feed, x, y, 5, pday, rng, PATCHES[min(len(PATCHES) - 1, patch_i + 1)])
                path = _write_feed(out / "lol" / f"events_{sid}_grid.jsonl.zst", feed.lines)
                series_rows.append({"series_id": sid, "event": event, "stage": "Playoffs",
                                    "scheduled_start": pday.isoformat().replace("+00:00", "Z"),
                                    "teams": f"{x['name']} vs {y['name']}", "file": f"lol/{path.name}",
                                    "ability_supplement": ""})
                games_rows += g
                roster_rows += r
                tally = {x["id"]: 0, y["id"]: 0}
                for gr in g:
                    tally[gr["winner_team_id"]] += 1
                finals.append(x if tally[x["id"]] > tally[y["id"]] else y)
                pday += timedelta(days=1)
            sid += 1
            feed = _Feed(str(sid))
            g, r, _ = _play_series(w, feed, finals[0], finals[1], 5, pday + timedelta(days=2), rng,
                                   PATCHES[min(len(PATCHES) - 1, patch_i + 1)])
            path = _write_feed(out / "lol" / f"events_{sid}_grid.jsonl.zst", feed.lines)
            series_rows.append({"series_id": sid, "event": event, "stage": "Finals",
                                "scheduled_start": (pday + timedelta(days=2)).isoformat().replace("+00:00", "Z"),
                                "teams": f"{finals[0]['name']} vs {finals[1]['name']}", "file": f"lol/{path.name}",
                                "ability_supplement": ""})
            games_rows += g
            roster_rows += r
        start += timedelta(days=60)
        patch_i += 2

    for r in games_rows:
        r["title"] = "lol"
    for r in roster_rows:
        r["title"] = "lol"
    _write_csv(out / "lol" / "series.csv", series_rows,
               ["series_id", "event", "stage", "scheduled_start", "teams", "file", "ability_supplement"])
    _write_csv(out / "meta" / "games.csv", games_rows,
               ["title", "series_id", "game_id", "game_number", "map", "patch", "started_at", "finished",
                "winner_team_id", "team1_id", "team1_name", "team1_side", "team1_score", "team2_id", "team2_name",
                "team2_side", "team2_score", "session", "session_valid"])
    _write_csv(out / "meta" / "rosters.csv", roster_rows,
               ["title", "series_id", "game_id", "game_number", "team_id", "team_name", "side", "player_id",
                "player_name", "character_id", "character_name", "participation_status", "session"])
    _write_csv(out / "meta" / "teams.csv",
               [{"title": "lol", "team_id": t["id"], "name": t["name"], "other_names": ""} for t in w.teams],
               ["title", "team_id", "name", "other_names"])
    _write_csv(out / "meta" / "characters.csv",
               [{"title": "lol", "character_id": w.champ_id[c], "name": c} for c in w.champs],
               ["title", "character_id", "name"])
    (out / "MOCK_DATA_README.txt").write_text(
        "Synthetic data generated by draftlab.mock. Fictional teams and players; not real matches.\n",
        encoding="utf-8")
    return {"series": len(series_rows), "games": len(games_rows), "teams": len(w.teams)}
