"""Command line entry point: python -m draftlab <command>."""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
from collections import Counter
from pathlib import Path

from . import grid, mock, stats

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def _shape(value, depth=0):
    """Keys-only outline of a JSON value, so schemas can be inspected without dumping data."""
    if depth > 3:
        return "..."
    if isinstance(value, dict):
        return {k: _shape(v, depth + 1) for k, v in list(value.items())[:25]}
    if isinstance(value, list):
        return [_shape(value[0], depth + 1)] if value else []
    return type(value).__name__


def cmd_mock(a):
    out = Path(a.out)
    summary = mock.generate(out, seed=a.seed)
    print(f"mock data written to {out}: {summary}")


def cmd_build(a):
    root = grid.data_dir(a.data)
    if not (root / "meta" / "games.csv").exists():
        print(f"No GRID data found at {root}. Clone the starter repo there or pass --data / STL_DATA_DIR.",
              file=sys.stderr)
        return 2

    def progress(i, n):
        if i == n or i % 50 == 0:
            print(f"  parsed {i}/{n} series", file=sys.stderr)

    games = grid.load_all(root, limit=a.limit, progress=progress)
    if not games:
        print("No valid games parsed.", file=sys.stderr)
        return 1
    source = a.source or ("mock" if (root / "MOCK_DATA_README.txt").exists() else "grid")
    pack = stats.build_pack(games, source=source, our_team_hint=a.our_team)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(pack, separators=(",", ":")), encoding="utf-8")
    m = pack["meta"]
    print(f"pack written to {out}: {m['games']} games, {m['series']} series, "
          f"{len(pack['teams'])} teams, draft order in {m['gamesWithDraftOrder']} games")
    if "eval" in pack["model"]:
        print(f"model eval: {pack['model']['eval']}")
    return 0


def cmd_inspect(a):
    root = grid.data_dir(a.data)
    rows = grid.read_csv(root / "lol" / "series.csv")
    if not rows:
        print(f"no lol/series.csv under {root}", file=sys.stderr)
        return 2
    row = next((r for r in rows if r["series_id"] == a.series), rows[0]) if a.series else rows[0]
    path = root / row["file"]
    counts = Counter()
    samples = {}
    for env in grid.read_envelopes(path):
        for e in env["events"]:
            counts[e["type"]] += 1
            if e["type"] in a.show and e["type"] not in samples:
                samples[e["type"]] = _shape(e)
    print(f"series {row['series_id']} ({row['teams']})")
    for t, n in counts.most_common():
        print(f"  {n:6d}  {t}")
    for t, s in samples.items():
        print(f"\nshape of first {t}:")
        print(json.dumps(s, indent=2))
    return 0


def cmd_serve(a):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))
    with http.server.ThreadingHTTPServer(("127.0.0.1", a.port), handler) as httpd:
        print(f"Fearless Draft Lab on http://127.0.0.1:{a.port}/  (Ctrl+C to stop)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="draftlab", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("mock", help="generate synthetic GRID-format data (fictional teams)")
    s.add_argument("--out", default=str(ROOT / ".mock-data"))
    s.add_argument("--seed", type=int, default=7)
    s.set_defaults(func=cmd_mock)

    s = sub.add_parser("build", help="parse GRID data into web/data/pack.json")
    s.add_argument("--data", help="data directory (default: $STL_DATA_DIR or ../stl-hackathon-2026-grid-starter)")
    s.add_argument("--out", default=str(WEB / "data" / "pack.json"))
    s.add_argument("--limit", type=int, help="only the most recent N series")
    s.add_argument("--our-team", default="Cloud9", help="substring of your team's name (default: Cloud9)")
    s.add_argument("--source", help="label shown in the UI (default: mock or grid)")
    s.set_defaults(func=cmd_build)

    s = sub.add_parser("inspect", help="event-type counts and keys-only shapes for one series")
    s.add_argument("--data")
    s.add_argument("--series")
    s.add_argument("--show", nargs="*", default=["team-picked-character", "team-banned-character",
                                                  "player-completed-slayDragon", "player-killed-player"])
    s.set_defaults(func=cmd_inspect)

    s = sub.add_parser("serve", help="serve the web app locally")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(func=cmd_serve)

    a = p.parse_args(argv)
    return a.func(a) or 0
