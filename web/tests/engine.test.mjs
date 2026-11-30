// Run: node --test web/tests  (after `python -m draftlab build`, or with the demo pack)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import * as E from "../engine.js";

const here = new URL("../data/", import.meta.url);
const file = existsSync(new URL("pack.json", here)) ? "pack.json" : "demo-pack.json";
const pack = JSON.parse(readFileSync(new URL(file, here), "utf8"));
const teams = Object.values(pack.teams).sort((a, b) => b.games - a.games);
const us = pack.meta.ourTeam;
const opp = teams.find((t) => t.id !== us).id;

function playOut(series) {
  // lock top recommendation / prediction for every step of the current game
  while (E.currentStep(pack, E.currentGame(series))) {
    const game = E.currentGame(series);
    const step = E.currentStep(pack, game);
    const ours = E.teamOnSide(series, game, step.side) === series.ourTeam;
    const choice = ours
      ? (step.type === "ban" ? E.recommendBans(pack, series, 1) : E.recommendPicks(pack, series, 1))[0].champ
      : E.predictOpponent(pack, series, 1)[0].champ;
    E.lockAction(pack, series, choice);
  }
}

test("draft order is the 20-step pro order", () => {
  assert.equal(pack.draftOrder.length, 20);
  assert.equal(pack.draftOrder.filter((s) => s.type === "pick").length, 10);
  assert.deepEqual(pack.draftOrder.slice(6, 12).map((s) => s.side[0]).join(""), "brrbbr");
});

test("role assignment fills five distinct roles for a standard lineup", () => {
  const roles = E.assignRoles(pack, ["Gnar", "Sejuani", "Azir", "Kai'Sa", "Rell"]);
  assert.deepEqual(roles, { Gnar: "top", Sejuani: "jungle", Azir: "mid", "Kai'Sa": "bot", Rell: "support" });
  assert.equal(E.fitsLineup(pack, ["Sejuani"], "Vi"), false, "second pure jungler should not fit");
  assert.equal(E.fitsLineup(pack, ["Sejuani"], "Gnar"), true);
});

test("a full game can be drafted with five valid picks per side", () => {
  const s = E.newSeries({ ourTeam: us, opponent: opp, mode: "hard", bestOf: 5 });
  playOut(s);
  const g = E.currentGame(s);
  assert.equal(g.actions.length, 20);
  assert.equal(new Set(g.actions).size, 20, "no champion used twice in one game");
  for (const side of ["blue", "red"]) {
    const picks = E.actionsOf(pack, g, side, "pick");
    assert.equal(new Set(Object.values(E.assignRoles(pack, picks))).size, 5);
  }
});

test("hard fearless locks both teams' previous picks; soft locks only your own", () => {
  const s = E.newSeries({ ourTeam: us, opponent: opp, mode: "hard", bestOf: 5 });
  playOut(s);
  const g1 = E.currentGame(s);
  const ourG1 = E.picksOfTeam(pack, s, g1, us);
  const oppG1 = E.picksOfTeam(pack, s, g1, opp);
  E.finishGame(s, "loss");
  assert.equal(s.games.length, 2);
  assert.equal(E.currentGame(s).ourSide, "blue", "loser gets blue by default");
  const locked = E.lockedFor(pack, s, us);
  for (const c of [...ourG1, ...oppG1]) assert.ok(locked.has(c), `${c} should be locked`);
  assert.throws(() => {
    // advance to our first pick and try a locked champion
    while (E.currentStep(pack, E.currentGame(s)).type === "ban") E.lockAction(pack, s, E.recommendBans(pack, s, 1)[0].champ);
    E.lockAction(pack, s, oppG1[0]);
  }, /Fearless/);
  for (const r of E.recommendPicks(pack, s, 20)) assert.ok(!locked.has(r.champ));

  s.mode = "soft";
  const soft = E.lockedFor(pack, s, us);
  for (const c of ourG1) assert.ok(soft.has(c));
  for (const c of oppG1) assert.ok(!soft.has(c));
  s.mode = "off";
  assert.equal(E.lockedFor(pack, s, us).size, 0);
});

test("series ends at the right score", () => {
  const s = E.newSeries({ ourTeam: us, opponent: opp, bestOf: 3 });
  playOut(s); E.finishGame(s, "win");
  playOut(s); E.finishGame(s, "win");
  assert.ok(E.seriesOver(s));
  assert.equal(s.games.length, 2);
});

test("ban recommendations target the opponent's own habits", () => {
  const s = E.newSeries({ ourTeam: us, opponent: opp });
  const bans = E.recommendBans(pack, s, 5);
  assert.equal(bans.length, 5);
  const topPicks = Object.keys(pack.teams[opp].picks).slice(0, 10);
  assert.ok(bans.filter((b) => topPicks.includes(b.champ)).length >= 3, JSON.stringify(bans.map((b) => b.champ)));
  for (const b of bans) assert.ok(b.reasons.length > 0);
});

test("win probability is a probability and responds to the draft", () => {
  const s = E.newSeries({ ourTeam: us, opponent: opp });
  playOut(s);
  const tl = E.winTimeline(pack, s);
  assert.equal(tl.length, 21);
  for (const p of tl) assert.ok(p > 0 && p < 1);
  assert.equal(new Set(tl.map((p) => p.toFixed(4))).size > 1, true, "timeline should move during picks");
  // symmetric: flipping our side keeps elo but changes the blue intercept direction only
  const blue = E.winProbability(pack, E.newSeries({ ourTeam: us, opponent: opp, ourSide: "blue" }));
  const red = E.winProbability(pack, E.newSeries({ ourTeam: us, opponent: opp, ourSide: "red" }));
  assert.ok(Math.abs(blue - red) < 0.15);
});

test("recommendations are fast enough for interactive use", () => {
  const s = E.newSeries({ ourTeam: us, opponent: opp });
  const t0 = performance.now();
  for (let i = 0; i < 5; i++) { E.recommendBans(pack, s); E.recommendPicks(pack, s); E.predictOpponent(pack, s); }
  const ms = (performance.now() - t0) / 5;
  assert.ok(ms < 300, `took ${ms.toFixed(0)}ms`);
});
