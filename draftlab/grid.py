"""Read the Sky's The Limit GRID starter data (or a mock with the same layout).

Layout expected under the data directory (see the starter repo README):

    lol/series.csv
    lol/events_{seriesId}_grid.jsonl.zst
    meta/games.csv, meta/rosters.csv, meta/teams.csv, meta/characters.csv

The data is licensed to registered participants only and must never be copied
into this repository. Point STL_DATA_DIR at a local clone instead.
"""

from __future__ import annotations

import csv
import io
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

DEFAULT_DATA_DIR = "../stl-hackathon-2026-grid-starter"

OBJECTIVE_TYPES = {
    "player-completed-slayVoidGrub": "grub",
    "player-completed-slayRiftHerald": "herald",
    "player-completed-slayBaron": "baron",
    # towers arrive both as *-destroyed-tower and *-completed-destroyTower; count one of them
    "player-destroyed-tower": "tower",
    "team-destroyed-tower": "tower",
}


def objective_kind(etype: str) -> str | None:
    """GRID names elemental drakes individually (slayMountainDrake, slayOceanDrake, ...)."""
    kind = OBJECTIVE_TYPES.get(etype)
    if kind:
        return kind
    if etype.startswith("player-completed-slay") and (etype.endswith("Drake") or etype.endswith("Dragon")):
        return "elder" if "Elder" in etype else "dragon"
    return None


def data_dir(explicit: str | os.PathLike | None = None) -> Path:
    return Path(explicit or os.environ.get("STL_DATA_DIR", DEFAULT_DATA_DIR)).expanduser()


def _open_text(path: Path) -> io.TextIOBase:
    if path.suffix != ".zst":
        return open(path, encoding="utf-8")
    try:
        from compression import zstd  # Python 3.14+
        return zstd.open(path, "rt", encoding="utf-8")
    except ImportError:
        import zstandard  # pip install zstandard (Python <= 3.13)
        return zstandard.open(path, "rt", encoding="utf-8")


def read_envelopes(path: Path) -> Iterator[dict]:
    with _open_text(path) as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def map_side(x: float, y: float) -> str:
    """Rough Summoner's Rift region: blue base is bottom-left, red base top-right."""
    if y - x > 2500:
        return "top"
    if x - y > 2500:
        return "bot"
    return "mid"


@dataclass
class TeamMacro:
    first_blood: bool = False
    first_blood_side: str | None = None
    first_dragon: bool = False
    first_dragon_sec: float | None = None
    first_tower: bool = False
    first_tower_sec: float | None = None
    grubs: int = 0
    heralds: int = 0
    dragons: int = 0
    barons: int = 0


@dataclass
class Game:
    series_id: str
    game_id: str
    game_number: int
    event: str = ""
    stage: str = ""
    started_at: str = ""
    patch: str = ""
    blue_id: str = ""
    red_id: str = ""
    names: dict[str, str] = field(default_factory=dict)
    winner_id: str = ""
    valid: bool = True
    # draft: ordered list of {"seq", "type": "ban"|"pick", "team": team_id, "champ": name}
    actions: list[dict] = field(default_factory=list)
    roster_picks: dict[str, list[str]] = field(default_factory=dict)
    macro: dict[str, TeamMacro] = field(default_factory=dict)

    def picks(self, team_id: str) -> list[str]:
        ordered = [a["champ"] for a in self.actions if a["type"] == "pick" and a["team"] == team_id]
        return ordered or list(self.roster_picks.get(team_id, []))

    def bans(self, team_id: str) -> list[str]:
        return [a["champ"] for a in self.actions if a["type"] == "ban" and a["team"] == team_id]

    def opponent(self, team_id: str) -> str:
        return self.red_id if team_id == self.blue_id else self.blue_id

    def side_of(self, team_id: str) -> str:
        return "blue" if team_id == self.blue_id else "red"


# --------------------------------------------------------------------------- meta


def load_games_from_meta(root: Path) -> dict[str, Game]:
    """Base game records (winner, sides, patch, picks) from meta/ without opening feeds."""
    series = {r["series_id"]: r for r in read_csv(root / "lol" / "series.csv")}
    games: dict[str, Game] = {}
    for r in read_csv(root / "meta" / "games.csv"):
        if r.get("title", "lol") != "lol" or r.get("session", "1") not in ("", "1"):
            continue
        sides = {r.get("team1_side", "").lower(): r["team1_id"], r.get("team2_side", "").lower(): r["team2_id"]}
        s = series.get(r["series_id"], {})
        games[r["game_id"]] = Game(
            series_id=r["series_id"],
            game_id=r["game_id"],
            game_number=int(r.get("game_number") or 0),
            event=s.get("event", ""),
            stage=s.get("stage", ""),
            started_at=r.get("started_at") or s.get("scheduled_start", ""),
            patch=r.get("patch", ""),
            blue_id=sides.get("blue", r["team1_id"]),
            red_id=sides.get("red", r["team2_id"]),
            names={r["team1_id"]: r.get("team1_name", ""), r["team2_id"]: r.get("team2_name", "")},
            winner_id=r.get("winner_team_id", ""),
            valid=str(r.get("session_valid", "true")).lower() not in ("false", "0"),
        )
    for r in read_csv(root / "meta" / "rosters.csv"):
        if r.get("title", "lol") != "lol" or r.get("session", "1") not in ("", "1"):
            continue
        g = games.get(r["game_id"])
        if g and r.get("character_name"):
            g.roster_picks.setdefault(r["team_id"], []).append(r["character_name"])
    return games


def player_team_map(root: Path) -> dict[tuple[str, str], str]:
    """(game_id, player_id) -> team_id, used to credit objectives to a team."""
    out = {}
    for r in read_csv(root / "meta" / "rosters.csv"):
        if r.get("title", "lol") == "lol":
            out[(r["game_id"], r["player_id"])] = r["team_id"]
    return out


def character_names(root: Path) -> dict[str, str]:
    return {r["character_id"]: r["name"] for r in read_csv(root / "meta" / "characters.csv")
            if r.get("title", "lol") == "lol"}


# --------------------------------------------------------------------------- feed


def _iso_seconds(ts: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


def _state_team_id(entity: dict) -> str | None:
    if entity.get("type") == "team" and entity.get("id"):
        return str(entity["id"])
    state = entity.get("state") or {}
    for key in ("teamId", "team_id"):
        if state.get(key):
            return str(state[key])
    team = state.get("team")
    if isinstance(team, dict) and team.get("id"):
        return str(team["id"])
    return None


def _position(entity: dict) -> tuple[float, float] | None:
    state = entity.get("state") or {}
    pos = state.get("position") or (state.get("game") or {}).get("position")
    if isinstance(pos, dict) and "x" in pos and "y" in pos:
        return float(pos["x"]), float(pos["y"])
    return None


def _draft_from_state(game_state: dict, champ_names: dict[str, str]) -> list[dict]:
    actions = []
    for i, a in enumerate(game_state.get("draftActions") or []):
        drafter = a.get("drafter") or {}
        draftable = a.get("draftable") or {}
        kind = str(a.get("type", "")).lower()
        if kind not in ("ban", "pick"):
            continue
        name = draftable.get("name") or champ_names.get(str(draftable.get("id")), str(draftable.get("id", "?")))
        actions.append({"seq": int(a.get("sequenceNumber") or i + 1), "type": kind,
                        "team": str(drafter.get("id", "")), "champ": name})
    return sorted(actions, key=lambda a: a["seq"])


def parse_feed(path: Path, games: dict[str, Game], player_team: dict[tuple[str, str], str],
               champ_names: dict[str, str]) -> None:
    """Fill draft actions and macro objectives for the games of one series feed."""
    started: dict[str, float] = {}
    rolled_back: set[str] = set()
    current: str | None = None
    event_drafts: dict[str, list[dict]] = {}
    state_drafts: dict[str, dict[int, dict]] = {}  # game -> sequenceNumber -> action
    first_seen: dict[str, set[str]] = {}

    for env in read_envelopes(path):
        if env.get("sequenceNumber") == 1 and started:
            break  # second feed session: the starter README says session 1 holds the real result
        t = _iso_seconds(env["occurredAt"])
        for e in env.get("events", []):
            etype = e.get("type", "")
            state_games = (e.get("seriesState") or {}).get("games") or []
            if etype == "series-started-game":
                current = str(e["target"]["id"])
                started[current] = t
                rolled_back.discard(current)
            elif etype == "series-!started-game":
                rolled_back.add(str(e["target"]["id"]))
            if len(state_games) == 1 and state_games[0].get("id"):
                current = str(state_games[0]["id"])
            for gs in state_games:
                # partial states carry only the newest draft action, full states carry all: merge by sequence
                if gs.get("draftActions"):
                    merged = state_drafts.setdefault(str(gs["id"]), {})
                    for a in _draft_from_state(gs, champ_names):
                        merged[a["seq"]] = a

            gid = current
            if gid is None or gid not in games:
                continue
            game = games[gid]

            if etype in ("team-picked-character", "team-banned-character"):
                tgt = e.get("target") or {}
                name = (tgt.get("state") or {}).get("name") or champ_names.get(str(tgt.get("id")), str(tgt.get("id")))
                lst = event_drafts.setdefault(gid, [])
                lst.append({"seq": len(lst) + 1, "type": "pick" if "picked" in etype else "ban",
                            "team": str(e["actor"]["id"]), "champ": name})
                continue

            kind = objective_kind(etype)
            is_kill = etype == "player-killed-player"
            if not kind and not is_kill:
                continue
            actor = e.get("actor") or {}
            team = _state_team_id(actor) or player_team.get((gid, str(actor.get("id"))))
            if team not in (game.blue_id, game.red_id):
                continue
            clock = None
            for gs in state_games:
                if str(gs.get("id")) == gid and isinstance(gs.get("clock"), dict):
                    clock = gs["clock"].get("currentSeconds")
            sec = float(clock) if clock is not None else t - started.get(gid, t)
            macro = game.macro.setdefault(team, TeamMacro())
            seen = first_seen.setdefault(gid, set())
            if is_kill:
                if "blood" not in seen:
                    seen.add("blood")
                    macro.first_blood = True
                    pos = _position(e.get("target") or {}) or _position(actor)
                    macro.first_blood_side = map_side(*pos) if pos else None
            elif kind == "dragon":
                macro.dragons += 1
                if "dragon" not in seen:
                    seen.add("dragon")
                    macro.first_dragon, macro.first_dragon_sec = True, sec
            elif kind == "tower":
                if "tower" not in seen:
                    seen.add("tower")
                    macro.first_tower, macro.first_tower_sec = True, sec
            elif kind == "grub":
                macro.grubs += 1
            elif kind == "herald":
                macro.heralds += 1
            elif kind == "baron":
                macro.barons += 1
            elif kind == "elder":
                macro.dragons += 1

    for gid in set(state_drafts) | set(event_drafts):
        if gid in games and gid not in rolled_back:
            # draftActions in state carry explicit ordering; fall back to event order
            from_state = [state_drafts[gid][k] for k in sorted(state_drafts.get(gid, {}))]
            games[gid].actions = from_state or event_drafts.get(gid, [])


def load_all(root: Path, limit: int | None = None, progress=None) -> list[Game]:
    games = load_games_from_meta(root)
    player_team = player_team_map(root)
    champ_names = character_names(root)
    series_rows = read_csv(root / "lol" / "series.csv")
    if limit:
        series_rows = series_rows[-limit:]
    keep = {r["series_id"] for r in series_rows}
    for i, row in enumerate(series_rows):
        path = root / row["file"]
        if path.exists():
            parse_feed(path, games, player_team, champ_names)
        if progress:
            progress(i + 1, len(series_rows))
    out = [g for g in games.values() if g.series_id in keep and g.valid and g.winner_id]
    out.sort(key=lambda g: (g.started_at, g.series_id, g.game_number))
    return out
