"""Tournament draft order and Fearless Draft availability rules."""

from __future__ import annotations

# Standard 20-step pro draft: 6 bans, 6 picks, 4 bans, 4 picks.
_ORDER = (
    [("blue", "ban"), ("red", "ban")] * 3
    + [("blue", "pick"), ("red", "pick"), ("red", "pick"), ("blue", "pick"), ("blue", "pick"), ("red", "pick")]
    + [("red", "ban"), ("blue", "ban")] * 2
    + [("red", "pick"), ("blue", "pick"), ("blue", "pick"), ("red", "pick")]
)
DRAFT_ORDER = [
    {"step": i + 1, "side": side, "type": kind, "phase": 1 if i < 12 else 2}
    for i, (side, kind) in enumerate(_ORDER)
]

FEARLESS_MODES = ("hard", "soft", "off")


def locked_champions(previous_games: list[dict], team: str, mode: str = "hard") -> set[str]:
    """Champions `team` may not pick in the next game of a series.

    previous_games: [{"picks": {team_id: [champ, ...]}}, ...]
    hard: anything picked by either team earlier in the series (LCK/LEC/LCS 2025+ style)
    soft: only champions this team itself picked earlier
    off:  normal tournament draft
    """
    if mode == "off":
        return set()
    out: set[str] = set()
    for g in previous_games:
        for t, champs in g["picks"].items():
            if mode == "hard" or t == team:
                out.update(champs)
    return out
