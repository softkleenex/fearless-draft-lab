"""End-to-end tests on synthetic GRID-format data. Run: python -m unittest discover -s tests"""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from draftlab import grid, mock, stats
from draftlab.champion_roles import assign_roles
from draftlab.cli import main


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name) / "data"
        cls.summary = mock.generate(cls.root, seed=11, splits=1)
        cls.games = grid.load_all(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_games_parsed_with_full_draft(self):
        self.assertEqual(len(self.games), self.summary["games"])
        for g in self.games:
            self.assertEqual(len(g.actions), 20, g.game_id)
            self.assertEqual(len(g.picks(g.blue_id)), 5)
            self.assertEqual(len(g.bans(g.red_id)), 5)
            self.assertEqual(set(g.picks(g.blue_id)), set(g.roster_picks[g.blue_id]))

    def test_mock_obeys_hard_fearless(self):
        by_series = {}
        for g in self.games:
            by_series.setdefault(g.series_id, []).extend(g.picks(g.blue_id) + g.picks(g.red_id))
        for sid, picks in by_series.items():
            dupes = [c for c, n in Counter(picks).items() if n > 1]
            self.assertFalse(dupes, f"series {sid} reused {dupes}")

    def test_macro_first_events_credited_once_per_game(self):
        for g in self.games:
            fb = sum(m.first_blood for m in g.macro.values())
            fd = sum(m.first_dragon for m in g.macro.values())
            self.assertEqual(fb, 1, g.game_id)
            self.assertEqual(fd, 1, g.game_id)
            for m in g.macro.values():
                if m.first_blood:
                    self.assertIn(m.first_blood_side, ("top", "mid", "bot"))
                if m.first_dragon:
                    self.assertGreater(m.first_dragon_sec, 200)

    def test_event_only_draft_fallback(self):
        """Feeds without draftActions in seriesState still yield the draft from pick/ban events."""
        series = grid.read_csv(self.root / "lol" / "series.csv")[0]
        src = self.root / series["file"]
        lines = list(grid.read_envelopes(src))
        for env in lines:
            for e in env["events"]:
                for gs in (e.get("seriesState") or {}).get("games", []):
                    gs.pop("draftActions", None)
        plain = Path(self.tmp.name) / "stripped.jsonl"
        plain.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
        games = grid.load_games_from_meta(self.root)
        grid.parse_feed(plain, games, grid.player_team_map(self.root), grid.character_names(self.root))
        parsed = [g for g in games.values() if g.series_id == series["series_id"]]
        self.assertTrue(parsed)
        reference = {g.game_id: g.actions for g in self.games}
        for g in parsed:
            self.assertEqual([(a["type"], a["team"], a["champ"]) for a in g.actions],
                             [(a["type"], a["team"], a["champ"]) for a in reference[g.game_id]])

    def test_pack_and_model(self):
        pack = stats.build_pack(self.games, source="mock", our_team_hint="Nimbus")
        self.assertEqual(pack["meta"]["games"], len(self.games))
        self.assertEqual(pack["teams"][pack["meta"]["ourTeam"]]["name"], "Nimbus")
        total_games = sum(t["games"] for t in pack["teams"].values())
        self.assertEqual(total_games, 2 * len(self.games))
        for t in pack["teams"].values():
            self.assertTrue(t["insights"], t["name"])
            for ins in t["insights"]:
                self.assertGreater(ins["evidence"]["of"], 0)
        m = pack["model"]
        self.assertIn("eval", m)
        self.assertLess(m["eval"]["logloss"], 0.75)
        self.assertGreater(m["wElo"], 0)
        json.dumps(pack)  # serialisable

    def test_elo_is_zero_sum(self):
        _, final = stats.elo_history(self.games)
        self.assertAlmostEqual(sum(final.values()) / len(final), 1500, places=6)

    def test_role_assignment(self):
        self.assertEqual(assign_roles(["Rell", "Kai'Sa", "Azir", "Sejuani", "Gnar"]),
                         {"Rell": "support", "Kai'Sa": "bot", "Azir": "mid", "Sejuani": "jungle", "Gnar": "top"})

    def test_cli_build_and_inspect(self):
        out = Path(self.tmp.name) / "pack.json"
        self.assertEqual(main(["build", "--data", str(self.root), "--out", str(out), "--our-team", "Nimbus"]), 0)
        self.assertEqual(json.loads(out.read_text())["meta"]["source"], "mock")
        self.assertEqual(main(["inspect", "--data", str(self.root)]), 0)

    def test_missing_data_dir_is_reported(self):
        self.assertEqual(main(["build", "--data", str(Path(self.tmp.name) / "nope")]), 2)


if __name__ == "__main__":
    unittest.main()
