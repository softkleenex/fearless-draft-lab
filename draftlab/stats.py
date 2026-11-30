"""Aggregate parsed games into a scouting pack: team tendencies, champion stats,
pair stats, insight cards and a small draft win-probability model."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import datetime, timezone

from .champion_roles import CHAMPION_ROLES, ROLES, assign_roles
from .draft_rules import DRAFT_ORDER, FEARLESS_MODES
from .grid import Game

PRIOR_GAMES = 12  # Beta prior strength (in games) pulling champion win rates toward 50%
ELO_K = 24


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def champ_logit(wins: float, games: float, prior: float = PRIOR_GAMES) -> float:
    return logit((wins + prior * 0.5) / (games + prior))


def pct(a: float, b: float) -> int:
    return round(100 * a / b) if b else 0


# --------------------------------------------------------------------------- elo


def elo_history(games: list[Game]) -> tuple[list[tuple[float, float]], dict[str, float]]:
    """Pre-game (blue, red) ratings for every game in order, plus final ratings."""
    rating: dict[str, float] = defaultdict(lambda: 1500.0)
    pre = []
    for g in games:
        rb, rr = rating[g.blue_id], rating[g.red_id]
        pre.append((rb, rr))
        expected = 1 / (1 + 10 ** ((rr - rb) / 400))
        score = 1.0 if g.winner_id == g.blue_id else 0.0
        rating[g.blue_id] = rb + ELO_K * (score - expected)
        rating[g.red_id] = rr - ELO_K * (score - expected)
    return pre, dict(rating)


# --------------------------------------------------------------------------- model


def _champ_counts(games: list[Game]) -> dict[str, list[int]]:
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for g in games:
        for team in (g.blue_id, g.red_id):
            won = int(g.winner_id == team)
            for c in g.picks(team):
                counts[c][0] += 1
                counts[c][1] += won
    return counts


def _features(g: Game, elo: tuple[float, float], counts, loo: bool) -> list[float]:
    def side_strength(team):
        total = 0.0
        won = int(g.winner_id == team)
        for c in g.picks(team):
            n, w = counts.get(c, (0, 0))
            if loo:  # leave this game out so the feature does not see its own result
                n, w = n - 1, w - won
            total += champ_logit(w, n)
        return total
    return [(elo[0] - elo[1]) / 400, side_strength(g.blue_id) - side_strength(g.red_id)]


def _fit_logistic(xs: list[list[float]], ys: list[int], l2: float = 0.01, iters: int = 3000, lr: float = 0.3):
    d = len(xs[0]) if xs else 0
    b0, w = 0.0, [0.0] * d
    n = len(xs) or 1
    for _ in range(iters):
        g0, gw = 0.0, [0.0] * d
        for x, y in zip(xs, ys):
            err = sigmoid(b0 + sum(wi * xi for wi, xi in zip(w, x))) - y
            g0 += err
            for i in range(d):
                gw[i] += err * x[i]
        b0 -= lr * g0 / n
        for i in range(d):
            w[i] -= lr * (gw[i] / n + l2 * w[i])
    return b0, w


def _logloss(ps: list[float], ys: list[int]) -> float:
    eps = 1e-9
    return -sum(y * math.log(p + eps) + (1 - y) * math.log(1 - p + eps) for p, y in zip(ps, ys)) / max(len(ys), 1)


def train_model(games: list[Game], elo_pre: list[tuple[float, float]]) -> dict:
    """Logistic model: P(blue wins) = sigmoid(b0 + wElo*eloDiff/400 + wDraft*draftDiff).

    Evaluated on a chronological 80/20 split (features for the test games use only
    training-period champion stats), then refit on everything for the app."""
    ys = [int(g.winner_id == g.blue_id) for g in games]
    out: dict = {"priorGames": PRIOR_GAMES, "eloK": ELO_K}
    cut = int(len(games) * 0.8)
    if cut >= 20 and len(games) - cut >= 10:
        train, test = games[:cut], games[cut:]
        counts = _champ_counts(train)
        xtr = [_features(g, e, counts, loo=True) for g, e in zip(train, elo_pre[:cut])]
        b0, w = _fit_logistic(xtr, ys[:cut])
        xte = [_features(g, e, counts, loo=False) for g, e in zip(test, elo_pre[cut:])]
        p = [sigmoid(b0 + w[0] * x[0] + w[1] * x[1]) for x in xte]
        base_rate = sum(ys[:cut]) / cut
        p_elo = [1 / (1 + 10 ** (-x[0])) for x in xte]
        out["eval"] = {
            "nTrain": cut, "nTest": len(test),
            "logloss": round(_logloss(p, ys[cut:]), 4),
            "accuracy": round(sum((pi > 0.5) == bool(y) for pi, y in zip(p, ys[cut:])) / len(test), 3),
            "baselineLogloss": round(_logloss([base_rate] * len(test), ys[cut:]), 4),
            "eloOnlyLogloss": round(_logloss(p_elo, ys[cut:]), 4),
            "eloOnlyAccuracy": round(sum((pi > 0.5) == bool(y) for pi, y in zip(p_elo, ys[cut:])) / len(test), 3),
        }
    counts = _champ_counts(games)
    xs = [_features(g, e, counts, loo=True) for g, e in zip(games, elo_pre)]
    b0, w = _fit_logistic(xs, ys) if xs else (0.0, [0.0, 0.0])
    out.update({"intercept": round(b0, 4), "wElo": round(w[0], 4), "wDraft": round(w[1], 4)})
    return out


# --------------------------------------------------------------------------- pack


def _team_record():
    return {
        "games": 0, "wins": 0, "series": set(),
        "picks": defaultdict(lambda: [0, 0]), "picksG1": Counter(), "picksLate": Counter(),
        "phase1Picks": Counter(), "firstPick": Counter(), "firstPickGames": 0,
        "bansBy": Counter(), "bansByPhase1": Counter(), "bansAgainst": Counter(),
        "bannedAgainstResult": defaultdict(lambda: [0, 0]),
        "side": {"blue": [0, 0], "red": [0, 0]},
        "byGameNumber": defaultdict(lambda: {"games": 0, "wins": 0, "champs": set()}),
        "roles": defaultdict(Counter), "players": defaultdict(Counter),
        "macro": defaultdict(float), "recent": [],
    }


def build_pack(games: list[Game], source: str, our_team_hint: str = "Cloud9") -> dict:
    elo_pre, elo_final = elo_history(games)
    teams: dict[str, dict] = defaultdict(_team_record)
    names: dict[str, str] = {}
    champs: dict[str, dict] = defaultdict(lambda: {"games": 0, "wins": 0, "bans": 0, "games_seen": 0})
    synergy: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    matchup: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    with_bans = 0

    for g in games:
        names.update({k: v for k, v in g.names.items() if v})
        if g.actions:
            with_bans += 1
        for team in (g.blue_id, g.red_id):
            opp = g.opponent(team)
            won = int(g.winner_id == team)
            side = g.side_of(team)
            r = teams[team]
            r["games"] += 1
            r["wins"] += won
            r["series"].add(g.series_id)
            r["side"][side][0] += 1
            r["side"][side][1] += won
            picks, bans = g.picks(team), g.bans(team)
            bucket = r["byGameNumber"][min(g.game_number, 5)]
            bucket["games"] += 1
            bucket["wins"] += won
            bucket["champs"].update(picks)
            for c in picks:
                r["picks"][c][0] += 1
                r["picks"][c][1] += won
                (r["picksG1"] if g.game_number == 1 else r["picksLate"] if g.game_number >= 3 else Counter())[c] += 1
                champs[c]["games"] += 1
                champs[c]["wins"] += won
            for c, role in assign_roles(picks).items():
                r["roles"][role][c] += 1
            team_actions = [a for a in g.actions if a["team"] == team]
            if team_actions:
                # phase-1 picks = this team's picks among the first 12 draft steps
                for a in g.actions[:12]:
                    if a["team"] == team and a["type"] == "pick":
                        r["phase1Picks"][a["champ"]] += 1
                first = next((a["champ"] for a in team_actions if a["type"] == "pick"), None)
                if first and side == "blue":
                    r["firstPick"][first] += 1
                    r["firstPickGames"] += 1
                for a in g.actions[:6]:
                    if a["team"] == team and a["type"] == "ban":
                        r["bansByPhase1"][a["champ"]] += 1
            for c in bans:
                r["bansBy"][c] += 1
                champs[c]["bans"] += 1
            for c in g.bans(opp):
                r["bansAgainst"][c] += 1
                r["bannedAgainstResult"][c][0] += 1
                r["bannedAgainstResult"][c][1] += won
            for i, a in enumerate(picks):
                for b in picks[i + 1:]:
                    key = "|".join(sorted((a, b)))
                    synergy[key][0] += 1
                    synergy[key][1] += won
            if side == "blue":
                for a in picks:
                    for b in g.picks(opp):
                        key = f"{a}>{b}"
                        matchup[key][0] += 1
                        matchup[key][1] += won
            m = g.macro.get(team)
            if m:
                r["macro"]["n"] += 1
                r["macro"]["firstBlood"] += m.first_blood
                r["macro"]["firstDragon"] += m.first_dragon
                r["macro"]["firstTower"] += m.first_tower
                r["macro"]["grubs"] += m.grubs
                r["macro"]["dragons"] += m.dragons
                r["macro"]["heralds"] += m.heralds
                if m.first_dragon_sec is not None:
                    r["macro"]["firstDragonSecSum"] += m.first_dragon_sec
                    r["macro"]["firstDragonSecN"] += 1
                if m.first_blood_side:
                    r["macro"][f"fb_{m.first_blood_side}"] += 1
            r["recent"].append({
                "seriesId": g.series_id, "date": g.started_at[:10], "event": g.event, "stage": g.stage,
                "gameNumber": g.game_number, "side": side, "win": bool(won), "opponent": opp,
                "picks": picks, "bans": bans, "oppPicks": g.picks(opp), "oppBans": g.bans(opp),
            })

    for c in champs:
        champs[c]["games_seen"] = len(games)

    # expand mirror-symmetric matchup stats (a vs b from red side counted as b vs a)
    matchup_full: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for key, (n, w) in matchup.items():
        a, b = key.split(">")
        matchup_full[f"{a}>{b}"][0] += n
        matchup_full[f"{a}>{b}"][1] += w
        matchup_full[f"{b}>{a}"][0] += n
        matchup_full[f"{b}>{a}"][1] += n - w

    team_out = {}
    for tid, r in teams.items():
        macro = r["macro"]
        mn = macro.get("n", 0)
        team_out[tid] = {
            "id": tid, "name": names.get(tid, tid), "games": r["games"], "wins": r["wins"],
            "series": len(r["series"]), "elo": round(elo_final.get(tid, 1500), 1),
            "picks": {c: v for c, v in sorted(r["picks"].items(), key=lambda kv: -kv[1][0])},
            "picksG1": dict(r["picksG1"]), "picksLate": dict(r["picksLate"]),
            "phase1Picks": dict(r["phase1Picks"]), "firstPick": dict(r["firstPick"]),
            "firstPickGames": r["firstPickGames"],
            "bansBy": dict(r["bansBy"]), "bansByPhase1": dict(r["bansByPhase1"]),
            "bansAgainst": dict(r["bansAgainst"]),
            "bannedAgainstResult": {c: v for c, v in r["bannedAgainstResult"].items()},
            "side": r["side"],
            "byGameNumber": {str(k): {"games": v["games"], "wins": v["wins"], "unique": len(v["champs"])}
                             for k, v in sorted(r["byGameNumber"].items())},
            "roles": {role: dict(r["roles"][role].most_common(8)) for role in ROLES},
            "macro": None if not mn else {
                "n": int(mn),
                "firstBloodPct": pct(macro["firstBlood"], mn),
                "firstDragonPct": pct(macro["firstDragon"], mn),
                "firstTowerPct": pct(macro["firstTower"], mn),
                "grubsPerGame": round(macro["grubs"] / mn, 2),
                "dragonsPerGame": round(macro["dragons"] / mn, 2),
                "heraldPct": pct(macro["heralds"], mn),
                "avgFirstDragonSec": round(macro["firstDragonSecSum"] / macro["firstDragonSecN"])
                if macro.get("firstDragonSecN") else None,
                "firstBloodSide": {s: int(macro.get(f"fb_{s}", 0)) for s in ("top", "mid", "bot")},
            },
            "recent": r["recent"][-15:][::-1],
        }
        team_out[tid]["insights"] = team_insights(team_out[tid])

    our = next((t for t in team_out.values() if our_team_hint.lower() in t["name"].lower()), None)
    if our is None and team_out:
        our = max(team_out.values(), key=lambda t: t["games"])

    return {
        "meta": {
            "source": source, "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "games": len(games), "series": len({g.series_id for g in games}),
            "gamesWithDraftOrder": with_bans,
            "patches": sorted({g.patch for g in games if g.patch}),
            "events": sorted({g.event for g in games if g.event}),
            "dateRange": [games[0].started_at[:10], games[-1].started_at[:10]] if games else [],
            "ourTeam": our["id"] if our else None,
        },
        "draftOrder": DRAFT_ORDER,
        "fearlessModes": list(FEARLESS_MODES),
        "roles": list(ROLES),
        "championRoles": {c: list(CHAMPION_ROLES.get(c, ROLES)) for c in sorted(set(champs) | set(CHAMPION_ROLES))},
        "champions": {c: {"games": v["games"], "wins": v["wins"], "bans": v["bans"],
                          "presence": pct(v["games"] / 2 + v["bans"] / 2, len(games))}
                      for c, v in sorted(champs.items())},
        "synergy": {k: v for k, v in synergy.items() if v[0] >= 2},
        "matchup": {k: v for k, v in matchup_full.items() if v[0] >= 2},
        "teams": team_out,
        "model": train_model(games, elo_pre),
    }


# --------------------------------------------------------------------------- insights


def team_insights(t: dict) -> list[dict]:
    """Plain-language, evidence-backed tendencies for one team (sorted by strength)."""
    out = []
    n = t["games"]
    if not n:
        return out
    name = t["name"]
    overall = t["wins"] / n

    for c, (k, w) in list(t["picks"].items())[:3]:
        if k >= 3:
            out.append({"kind": "comfort", "champ": c, "score": k / n,
                        "text": f"{name} picked {c} in {pct(k, n)}% of games ({k}/{n}), winning {pct(w, k)}%.",
                        "evidence": {"n": k, "of": n}})

    fp_n = t["firstPickGames"]
    if fp_n >= 4 and t["firstPick"]:
        c, k = max(t["firstPick"].items(), key=lambda kv: kv[1])
        if k / fp_n >= 0.25:
            out.append({"kind": "firstPick", "champ": c, "score": k / fp_n,
                        "text": f"On blue side, {name} first-picks {c} in {pct(k, fp_n)}% of drafts ({k}/{fp_n}).",
                        "evidence": {"n": k, "of": fp_n}})

    for c, k in sorted(t["bansByPhase1"].items(), key=lambda kv: -kv[1])[:2]:
        if k >= 3:
            out.append({"kind": "banHabit", "champ": c, "score": k / n,
                        "text": f"{name} spends a phase-1 ban on {c} in {pct(k, n)}% of games ({k}/{n}).",
                        "evidence": {"n": k, "of": n}})

    # "How to win": champions whose ban against them coincides with a lower win rate
    best = None
    for c, (k, w) in t["bannedAgainstResult"].items():
        picked = t["picks"].get(c, [0, 0])
        if k < 3 or picked[0] < 3:
            continue
        wr_banned = w / k
        wr_picked = picked[1] / picked[0]
        drop = wr_picked - wr_banned
        if drop >= 0.1 and (best is None or drop * math.sqrt(k) > best[0]):
            best = (drop * math.sqrt(k), c, k, w, picked)
    if best:
        _, c, k, w, picked = best
        out.append({"kind": "howToWin", "champ": c, "score": 1.0 + best[0],
                    "text": (f"Ban {c}: {name} win {pct(picked[1], picked[0])}% when they play it "
                             f"({picked[0]} games) but {pct(w, k)}% when it is banned against them ({k} games)."),
                    "evidence": {"n": k, "of": n}})

    g1 = t["byGameNumber"].get("1")
    late = [v for key, v in t["byGameNumber"].items() if int(key) >= 3]
    late_games = sum(v["games"] for v in late)
    if g1 and late_games >= 3:
        late_wins = sum(v["wins"] for v in late)
        shift = late_wins / late_games - g1["wins"] / g1["games"]
        out.append({"kind": "fearless", "score": abs(shift) + 0.2,
                    "text": (f"Fearless depth: {name} win {pct(g1['wins'], g1['games'])}% of game 1s "
                             f"but {pct(late_wins, late_games)}% of games 3-5 ({late_games} games)."),
                    "evidence": {"n": late_games, "of": n}})
        g1_top = sorted(t["picksG1"].items(), key=lambda kv: -kv[1])[:3]
        late_only = [c for c, _ in sorted(t["picksLate"].items(), key=lambda kv: -kv[1])
                     if t["picksG1"].get(c, 0) == 0][:3]
        if g1_top and late_only:
            out.append({"kind": "fearlessPool", "score": 0.5,
                        "text": (f"Game-1 priorities: {', '.join(c for c, _ in g1_top)}. "
                                 f"Once those are burned they turn to {', '.join(late_only)} in games 3-5."),
                        "evidence": {"n": late_games, "of": n}})

    m = t.get("macro")
    if m and m["n"] >= 5:
        sides = m["firstBloodSide"]
        fb_total = sum(sides.values())
        if fb_total >= 4:
            s, k = max(sides.items(), key=lambda kv: kv[1])
            if k / fb_total >= 0.5:
                out.append({"kind": "macro", "score": k / fb_total * 0.8,
                            "text": f"{name} get first blood {m['firstBloodPct']}% of games; {pct(k, fb_total)}% of "
                                    f"those happen {s}side ({k}/{fb_total}) - expect early jungle pressure there.",
                            "evidence": {"n": k, "of": fb_total}})
        out.append({"kind": "macro", "score": 0.3,
                    "text": f"{name} secure first dragon {m['firstDragonPct']}% of games and average "
                            f"{m['grubsPerGame']} void grubs per game.",
                    "evidence": {"n": m["n"], "of": m["n"]}})

    side = t["side"]
    if side["blue"][0] >= 4 and side["red"][0] >= 4:
        b = side["blue"][1] / side["blue"][0]
        r = side["red"][1] / side["red"][0]
        if abs(b - r) >= 0.15:
            better = "blue" if b > r else "red"
            out.append({"kind": "side", "score": abs(b - r),
                        "text": f"{name} win {pct(side['blue'][1], side['blue'][0])}% on blue vs "
                                f"{pct(side['red'][1], side['red'][0])}% on red - give them {('red' if better == 'blue' else 'blue')} when you have side choice.",
                        "evidence": {"n": min(side['blue'][0], side['red'][0]), "of": n}})

    out.sort(key=lambda x: -x["score"])
    for x in out:
        x["overallWinPct"] = pct(overall * n, n)
    return out
