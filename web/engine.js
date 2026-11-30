// Draft engine: Fearless availability, recommendations and win probability.
// Pure functions over the scouting pack built by `python -m draftlab build`.

export const ROLES = ["top", "jungle", "mid", "bot", "support"];

const sigmoid = (x) => 1 / (1 + Math.exp(-x));
const logit = (p) => {
  const q = Math.min(Math.max(p, 1e-6), 1 - 1e-6);
  return Math.log(q / (1 - q));
};
const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);

// ---------------------------------------------------------------- series state

export function newSeries({ ourTeam, opponent, mode = "hard", bestOf = 3, ourSide = "blue" }) {
  return { ourTeam, opponent, mode, bestOf, games: [{ ourSide, actions: [], result: null }] };
}

export const currentGame = (series) => series.games[series.games.length - 1];
export const gameNumber = (series) => series.games.length;

export function currentStep(pack, game) {
  return pack.draftOrder[game.actions.length] || null;
}

export function teamOnSide(series, game, side) {
  return side === game.ourSide ? series.ourTeam : series.opponent;
}

export function sideOf(series, game, team) {
  return team === series.ourTeam ? game.ourSide : game.ourSide === "blue" ? "red" : "blue";
}

export function actionsOf(pack, game, side, type) {
  return game.actions.filter((c, i) => pack.draftOrder[i].side === side && pack.draftOrder[i].type === type);
}

export function picksOfTeam(pack, series, game, team) {
  return actionsOf(pack, game, sideOf(series, game, team), "pick");
}

/** Champions `team` cannot pick in the current game because of Fearless rules. */
export function lockedFor(pack, series, team) {
  const out = new Map(); // champ -> game number it was used in
  if (series.mode === "off") return out;
  series.games.slice(0, -1).forEach((g, idx) => {
    for (const t of [series.ourTeam, series.opponent]) {
      if (series.mode === "soft" && t !== team) continue;
      for (const c of picksOfTeam(pack, series, g, t)) if (!out.has(c)) out.set(c, idx + 1);
    }
  });
  return out;
}

export function takenThisGame(game) {
  return new Set(game.actions);
}

export function seriesOver(series) {
  const need = Math.floor(series.bestOf / 2) + 1;
  const wins = series.games.filter((g) => g.result === "win").length;
  const losses = series.games.filter((g) => g.result === "loss").length;
  return wins >= need || losses >= need;
}

export function lockAction(pack, series, champ) {
  const game = currentGame(series);
  const step = currentStep(pack, game);
  if (!step) throw new Error("draft is complete");
  if (takenThisGame(game).has(champ)) throw new Error(`${champ} is already picked or banned`);
  if (step.type === "pick" && lockedFor(pack, series, teamOnSide(series, game, step.side)).has(champ)) {
    throw new Error(`${champ} was already used this series (Fearless)`);
  }
  game.actions.push(champ);
  return step;
}

export function undo(series) {
  currentGame(series).actions.pop();
}

export function finishGame(series, result, nextOurSide) {
  const game = currentGame(series);
  game.result = result;
  if (!seriesOver(series) && series.games.length < series.bestOf) {
    series.games.push({ ourSide: nextOurSide || (result === "loss" ? "blue" : "red"), actions: [], result: null });
  }
}

// ---------------------------------------------------------------- roles

export function rolesFor(pack, champ) {
  return pack.championRoles[champ] || ROLES;
}

function* permutations(arr, k) {
  if (k === 0) { yield []; return; }
  for (let i = 0; i < arr.length; i++) {
    const rest = arr.slice(0, i).concat(arr.slice(i + 1));
    for (const p of permutations(rest, k - 1)) yield [arr[i], ...p];
  }
}

function bestAssignment(pack, champs) {
  const list = champs.slice(0, 5);
  let best = null;
  for (const perm of permutations(ROLES, list.length)) {
    let cost = 0;
    let offRole = 0;
    list.forEach((c, i) => {
      const idx = rolesFor(pack, c).indexOf(perm[i]);
      if (idx < 0) offRole += 1;
      cost += idx >= 0 ? idx : 10;
    });
    if (!best || cost < best.cost) best = { cost, offRole, perm, list };
  }
  return best;
}

/** Best-fit role for each pick (same cost model as the Python pipeline). */
export function assignRoles(pack, champs) {
  const best = bestAssignment(pack, champs);
  const out = {};
  if (best) best.list.forEach((c, i) => (out[c] = best.perm[i]));
  return out;
}

export function openRoles(pack, champs) {
  const used = new Set(Object.values(assignRoles(pack, champs)));
  return ROLES.filter((r) => !used.has(r));
}

/** Can `champ` join the lineup without forcing anyone into an off-role? */
export function fitsLineup(pack, champs, champ) {
  if (champs.length >= 5) return false;
  const before = champs.length ? bestAssignment(pack, champs).offRole : 0;
  return bestAssignment(pack, [...champs, champ]).offRole === before;
}

// ---------------------------------------------------------------- statistics

export function champStrength(pack, champ) {
  const c = pack.champions[champ];
  const k = pack.model.priorGames;
  return c ? logit((c.wins + k * 0.5) / (c.games + k)) : 0;
}

function globalPickRate(pack, champ) {
  const c = pack.champions[champ];
  return c ? c.games / (2 * Math.max(pack.meta.games, 1)) : 0;
}

/** Probability the team plays `champ` in a game, smoothed toward the league rate.
 *  In Fearless games 3+ their late-series habits get extra weight. */
export function pickProbability(pack, teamId, champ, gameNo = 1) {
  const t = pack.teams[teamId];
  if (!t) return globalPickRate(pack, champ);
  const alpha = 6;
  const n = (t.picks[champ] || [0, 0])[0];
  let p = (n + alpha * globalPickRate(pack, champ)) / (t.games + alpha);
  if (gameNo >= 3) {
    const lateGames = Object.entries(t.byGameNumber).filter(([k]) => +k >= 3).reduce((s, [, v]) => s + v.games, 0);
    if (lateGames) {
      const late = ((t.picksLate[champ] || 0) + alpha * globalPickRate(pack, champ)) / (lateGames + alpha);
      p = 0.5 * p + 0.5 * late;
    }
  }
  return p;
}

function teamLift(pack, teamId, champ) {
  const t = pack.teams[teamId];
  if (!t || !t.games) return 0;
  const [n, w] = t.picks[champ] || [0, 0];
  const base = t.wins / t.games;
  const prior = 12;
  return (w + prior * base) / (n + prior) - base;
}

function pairLogit(table, key, prior = 16) {
  const v = table[key];
  if (!v) return 0;
  return logit((v[1] + prior * 0.5) / (v[0] + prior));
}

// ---------------------------------------------------------------- recommendations

function context(pack, series) {
  const game = currentGame(series);
  const step = currentStep(pack, game);
  const ourPicks = picksOfTeam(pack, series, game, series.ourTeam);
  const oppPicks = picksOfTeam(pack, series, game, series.opponent);
  return { game, step, ourPicks, oppPicks, taken: takenThisGame(game), gameNo: gameNumber(series) };
}

export function recommendBans(pack, series, k = 8) {
  const { oppPicks, taken, gameNo } = context(pack, series);
  const oppLocked = lockedFor(pack, series, series.opponent);
  const opp = pack.teams[series.opponent];
  const out = [];
  for (const champ of Object.keys(pack.championRoles)) {
    if (taken.has(champ) || oppLocked.has(champ)) continue;
    if (!fitsLineup(pack, oppPicks, champ)) continue;
    const p = pickProbability(pack, series.opponent, champ, gameNo);
    const lift = teamLift(pack, series.opponent, champ);
    const meta = champStrength(pack, champ);
    const score = p * (1 + 2.5 * Math.max(lift, 0)) + 0.08 * Math.max(meta, 0);
    const [n, w] = (opp && opp.picks[champ]) || [0, 0];
    const reasons = [];
    if (n) reasons.push(`${opp.name} played it ${n}/${opp.games} games, ${pct(w, n)}% win`);
    else reasons.push(`not in ${opp ? opp.name : "their"} history; league presence ${(pack.champions[champ] || {}).presence || 0}%`);
    if (lift > 0.05) reasons.push(`+${Math.round(lift * 100)}pp over their usual win rate`);
    if (gameNo >= 3 && opp && opp.picksLate[champ]) reasons.push(`late-series pick (${opp.picksLate[champ]}x in games 3-5)`);
    out.push({ champ, score, parts: { opponentPick: p, lift, meta }, reasons, sample: n });
  }
  return out.sort((a, b) => b.score - a.score).slice(0, k);
}

export function recommendPicks(pack, series, k = 8) {
  const { ourPicks, oppPicks, taken, gameNo } = context(pack, series);
  const ourLocked = lockedFor(pack, series, series.ourTeam);
  const oppLocked = lockedFor(pack, series, series.opponent);
  const us = pack.teams[series.ourTeam];
  const gamesLeft = series.bestOf - gameNo;
  const out = [];
  for (const champ of Object.keys(pack.championRoles)) {
    if (taken.has(champ) || ourLocked.has(champ)) continue;
    if (!fitsLineup(pack, ourPicks, champ)) continue;
    const comfort = pickProbability(pack, series.ourTeam, champ, gameNo);
    const lift = teamLift(pack, series.ourTeam, champ);
    const meta = champStrength(pack, champ);
    const counter = oppPicks.length
      ? oppPicks.reduce((s, o) => s + pairLogit(pack.matchup, `${champ}>${o}`), 0) / oppPicks.length : 0;
    const synergy = ourPicks.length
      ? ourPicks.reduce((s, o) => s + pairLogit(pack.synergy, [champ, o].sort().join("|")), 0) / ourPicks.length : 0;
    const oppWants = oppLocked.has(champ) ? 0 : pickProbability(pack, series.opponent, champ, gameNo);
    // In hard Fearless a pick also removes the champion from the opponent for the rest of the series.
    const deny = oppWants * (series.mode === "hard" ? 1 + 0.3 * gamesLeft : 1);
    const parts = { comfort: 2.0 * comfort, form: 1.2 * lift, meta: 0.6 * meta, counter: 0.8 * counter,
      synergy: 0.5 * synergy, deny: 0.8 * deny };
    const score = Object.values(parts).reduce((a, b) => a + b, 0);
    const [n, w] = (us && us.picks[champ]) || [0, 0];
    const reasons = [];
    if (n) reasons.push(`${us.name} played it ${n}x, ${pct(w, n)}% win`);
    if (Math.abs(counter) > 0.05) reasons.push(`${counter > 0 ? "favourable" : "unfavourable"} into their picks`);
    if (synergy > 0.05) reasons.push("pairs well with your picks");
    if (oppWants >= 0.08) reasons.push(series.mode === "hard" && gamesLeft > 0
      ? `denies a ${opponentName(pack, series)} favourite for the rest of the series`
      : `denies a ${opponentName(pack, series)} favourite`);
    if (series.mode !== "off" && gamesLeft > 0 && comfort > 0.25) reasons.push(`burns a core pick for games ${gameNo + 1}+`);
    if (!reasons.length) reasons.push(`league win-rate signal ${meta >= 0 ? "+" : ""}${meta.toFixed(2)}`);
    out.push({ champ, score, parts, reasons, sample: n, role: assignRoles(pack, [...ourPicks, champ])[champ] });
  }
  return out.sort((a, b) => b.score - a.score).slice(0, k);
}

function opponentName(pack, series) {
  return (pack.teams[series.opponent] || {}).name || "opponent";
}

/** What the opponent is likely to do on their current step. */
export function predictOpponent(pack, series, k = 6) {
  const { step, oppPicks, ourPicks, taken, gameNo } = context(pack, series);
  if (!step) return [];
  const opp = pack.teams[series.opponent];
  const scores = [];
  if (step.type === "pick") {
    const locked = lockedFor(pack, series, series.opponent);
    for (const champ of Object.keys(pack.championRoles)) {
      if (taken.has(champ) || locked.has(champ) || !fitsLineup(pack, oppPicks, champ)) continue;
      scores.push({ champ, w: pickProbability(pack, series.opponent, champ, gameNo) });
    }
  } else {
    const ourLocked = lockedFor(pack, series, series.ourTeam);
    for (const champ of Object.keys(pack.championRoles)) {
      if (taken.has(champ) || ourLocked.has(champ) || !fitsLineup(pack, ourPicks, champ)) continue;
      const habit = opp ? (opp.bansBy[champ] || 0) / Math.max(opp.games, 1) : 0;
      scores.push({ champ, w: 0.6 * habit + 0.4 * pickProbability(pack, series.ourTeam, champ, gameNo) });
    }
  }
  const total = scores.reduce((s, x) => s + x.w, 0) || 1;
  return scores.sort((a, b) => b.w - a.w).slice(0, k).map((x) => ({ champ: x.champ, probability: x.w / total }));
}

// ---------------------------------------------------------------- win probability

export function winProbability(pack, series, game = currentGame(series), upTo = game.actions.length) {
  const m = pack.model;
  const partial = { ...game, actions: game.actions.slice(0, upTo) };
  const blueTeam = teamOnSide(series, game, "blue");
  const redTeam = teamOnSide(series, game, "red");
  const elo = (t) => (pack.teams[t] ? pack.teams[t].elo : 1500);
  const draft = (side) => actionsOf(pack, partial, side, "pick").reduce((s, c) => s + champStrength(pack, c), 0);
  const pBlue = sigmoid(m.intercept + (m.wElo * (elo(blueTeam) - elo(redTeam))) / 400 + m.wDraft * (draft("blue") - draft("red")));
  return game.ourSide === "blue" ? pBlue : 1 - pBlue;
}

export function winTimeline(pack, series, game = currentGame(series)) {
  const out = [];
  for (let i = 0; i <= game.actions.length; i++) out.push(winProbability(pack, series, game, i));
  return out;
}
