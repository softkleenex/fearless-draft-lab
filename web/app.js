import * as E from "./engine.js";

const app = document.getElementById("app");
const STORE_KEY = "fearless-draft-lab:v1";
const ROLE_COLORS = { top: "var(--top)", jungle: "var(--jungle)", mid: "var(--mid)", bot: "var(--bot)", support: "var(--support)" };
const PART_COLORS = { comfort: "var(--accent)", form: "var(--good)", meta: "var(--top)", counter: "var(--warn)",
  synergy: "var(--support)", deny: "var(--red)", opponentPick: "var(--red)", lift: "var(--good)" };

let pack = null;
const ui = { tab: "draft", scoutTeam: null, search: "", role: "all" };
let series = null;

// ------------------------------------------------------------------ helpers

const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);
const teamName = (id) => (pack.teams[id] ? pack.teams[id].name : "?");

function hue(name) {
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return h;
}

function tile(champ) {
  const initials = champ.replace(/[^A-Za-z ]/g, "").split(" ").map((w) => w[0]).join("").slice(0, 2) || champ.slice(0, 2);
  const role = (pack.championRoles[champ] || [])[0];
  return `<span class="tile" style="background:hsl(${hue(champ)} 45% 38%);--role:${ROLE_COLORS[role] || "var(--accent)"}" aria-hidden="true">${esc(initials)}</span>`;
}

function save() {
  try { localStorage.setItem(STORE_KEY, JSON.stringify({ series, source: pack.meta.source, generatedAt: pack.meta.generatedAt })); } catch { /* storage unavailable */ }
}

function restore() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
    if (raw && raw.source === pack.meta.source && raw.series && pack.teams[raw.series.ourTeam] && pack.teams[raw.series.opponent]) return raw.series;
  } catch { /* ignore */ }
  return null;
}

function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2600);
}

function teamsSorted() {
  return Object.values(pack.teams).sort((a, b) => a.name.localeCompare(b.name));
}

function defaultOpponent(ours) {
  return Object.values(pack.teams).filter((t) => t.id !== ours).sort((a, b) => b.elo - a.elo)[0].id;
}

function sparkline(values, w = 160, h = 40) {
  if (values.length < 2) values = [values[0] ?? 0.5, values[0] ?? 0.5];
  const xs = (i) => (i / (values.length - 1)) * (w - 4) + 2;
  const ys = (v) => h - 2 - v * (h - 4);
  const d = values.map((v, i) => `${i ? "L" : "M"}${xs(i).toFixed(1)},${ys(v).toFixed(1)}`).join("");
  const last = values[values.length - 1];
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="Win probability through the draft">
    <line x1="0" x2="${w}" y1="${ys(0.5)}" y2="${ys(0.5)}" stroke="var(--line)" stroke-dasharray="3 3"/>
    <path d="${d}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>
    <circle cx="${xs(values.length - 1)}" cy="${ys(last)}" r="3" fill="var(--accent)"/></svg>`;
}

// ------------------------------------------------------------------ scout view

function renderScout() {
  const t = pack.teams[ui.scoutTeam];
  const n = t.games;
  const options = teamsSorted().map((x) => `<option value="${esc(x.id)}" ${x.id === t.id ? "selected" : ""}>${esc(x.name)}</option>`).join("");
  const insights = t.insights.map((i) => `
    <article class="insight ${esc(i.kind)}">
      <div class="kind">${esc({ comfort: "Comfort pick", firstPick: "First-pick habit", banHabit: "Ban habit", howToWin: "How to win",
        fearless: "Fearless depth", fearlessPool: "Fearless pool shift", macro: "Macro context", side: "Side preference" }[i.kind] || i.kind)}</div>
      <p>${esc(i.text)}</p>
      <div class="evidence"><span>n=${i.evidence.n} of ${i.evidence.of}</span><span class="bar"><i style="width:${pct(i.evidence.n, i.evidence.of)}%"></i></span></div>
    </article>`).join("");

  const pickRows = Object.entries(t.picks).slice(0, 12).map(([c, [k, w]]) => `
    <tr><td><span class="cn">${tile(c)}${esc(c)}</span></td>
      <td class="r"><span class="meter"><i style="width:${pct(k, n)}%"></i></span>${pct(k, n)}%</td>
      <td class="r">${k}</td><td class="r">${pct(w, k)}%</td>
      <td class="r">${t.picksG1[c] || 0}</td><td class="r">${t.picksLate[c] || 0}</td></tr>`).join("");

  const topCounts = (obj, k = 8) => Object.entries(obj).sort((a, b) => b[1] - a[1]).slice(0, k);
  const banList = (obj, label) => `<table><thead><tr><th>${label}</th><th class="r">Games</th><th class="r">Rate</th></tr></thead><tbody>
    ${topCounts(obj).map(([c, k]) => `<tr><td><span class="cn">${tile(c)}${esc(c)}</span></td><td class="r">${k}</td><td class="r">${pct(k, n)}%</td></tr>`).join("")}
    </tbody></table>`;

  const gn = Object.entries(t.byGameNumber);
  const maxUnique = Math.max(...gn.map(([, v]) => v.unique), 1);
  const fearlessChart = `<svg viewBox="0 0 320 150" width="100%" role="img" aria-label="Win rate and champion pool by game number">
    ${gn.map(([k, v], i) => {
      const x = 30 + i * 58;
      const wr = v.wins / v.games;
      const hU = (v.unique / maxUnique) * 90;
      return `<rect x="${x}" y="${110 - hU}" width="20" height="${hU}" rx="3" fill="var(--panel-2)" stroke="var(--line)"/>
        <rect x="${x + 22}" y="${110 - wr * 90}" width="20" height="${wr * 90}" rx="3" fill="var(--accent)"/>
        <text x="${x + 21}" y="128" text-anchor="middle" font-size="11" fill="var(--muted)">G${k}</text>
        <text x="${x + 32}" y="${104 - wr * 90}" text-anchor="middle" font-size="10" fill="var(--text)">${Math.round(wr * 100)}%</text>
        <text x="${x + 10}" y="${104 - hU}" text-anchor="middle" font-size="10" fill="var(--muted)">${v.unique}</text>
        <text x="${x + 21}" y="143" text-anchor="middle" font-size="9" fill="var(--muted)">n=${v.games}</text>`;
    }).join("")}</svg>
    <p class="small muted">Grey: distinct champions played. Blue: win rate. Hard Fearless burns the comfort pool as the series goes on.</p>`;

  const m = t.macro;
  let macro = `<p class="muted">No objective events in the feed for this team.</p>`;
  if (m) {
    const s = m.firstBloodSide;
    const tot = s.top + s.mid + s.bot || 1;
    const op = (k) => (0.12 + 0.75 * (k / tot)).toFixed(2);
    macro = `<div class="row" style="align-items:flex-start;gap:18px">
      <svg width="150" height="150" viewBox="0 0 150 150" role="img" aria-label="Where this team's first bloods happen">
        <rect x="1" y="1" width="148" height="148" rx="10" fill="var(--panel-2)" stroke="var(--line)"/>
        <polygon points="1,1 1,149 30,149 1,120" fill="none"/>
        <path d="M8,8 L8,142 L142,142" fill="none" stroke="var(--line)" stroke-width="10" opacity="0.6"/>
        <path d="M8,8 L142,8 L142,142" fill="none" stroke="var(--line)" stroke-width="10" opacity="0.6"/>
        <polygon points="1,1 100,1 1,100" fill="var(--support)" opacity="${op(s.top)}"/>
        <polygon points="149,149 50,149 149,50" fill="var(--support)" opacity="${op(s.bot)}"/>
        <polygon points="100,1 149,1 149,50 50,149 1,149 1,100" fill="var(--support)" opacity="${op(s.mid) * 0.6}"/>
        <line x1="149" y1="1" x2="1" y2="149" stroke="var(--text)" stroke-width="2" opacity="0.35"/>
        <text x="30" y="40" font-size="12" fill="var(--text)">${pct(s.top, tot)}%</text>
        <text x="62" y="80" font-size="12" fill="var(--text)">${pct(s.mid, tot)}%</text>
        <text x="100" y="120" font-size="12" fill="var(--text)">${pct(s.bot, tot)}%</text>
        <circle cx="14" cy="136" r="7" fill="var(--blue)"/><circle cx="136" cy="14" r="7" fill="var(--red)"/>
      </svg>
      <div class="kpis" style="flex-direction:column">
        <div class="kpi"><b>${m.firstBloodPct}%</b><span>First blood</span></div>
        <div class="kpi"><b>${m.firstDragonPct}%</b><span>First dragon${m.avgFirstDragonSec ? ` · avg ${Math.floor(m.avgFirstDragonSec / 60)}:${String(m.avgFirstDragonSec % 60).padStart(2, "0")}` : ""}</span></div>
      </div>
      <div class="kpis" style="flex-direction:column">
        <div class="kpi"><b>${m.grubsPerGame}</b><span>Void grubs / game</span></div>
        <div class="kpi"><b>${m.firstTowerPct}%</b><span>First tower</span></div>
      </div></div>
      <p class="small muted">Map: where their first bloods happened (top side / river-mid / bot side), n=${tot}. Supporting context for jungle and support picks.</p>`;
  }

  const recent = t.recent.slice(0, 8).map((g) => `
    <div class="recent-game">
      <div><div class="${g.win ? "win" : "loss"}">${g.win ? "W" : "L"} · G${g.gameNumber}</div>
        <div class="small muted">${esc(g.date)} · ${esc(g.side)}</div><div class="small">vs ${esc(teamName(g.opponent))}</div></div>
      <div class="stack" style="gap:4px">
        <div class="chips">${g.picks.map((c) => `<span class="chip ${esc(g.side)}">${esc(c)}</span>`).join("")}</div>
        <div class="chips">${g.bans.map((c) => `<span class="chip ban">${esc(c)}</span>`).join("")}</div>
      </div></div>`).join("");

  app.innerHTML = `
    <div class="scout-head">
      <div class="stack" style="gap:8px">
        <label class="field">Opponent<select id="scout-team">${options}</select></label>
      </div>
      <div class="kpis">
        <div class="kpi"><b>${t.wins}-${t.games - t.wins}</b><span>Games W-L</span></div>
        <div class="kpi"><b>${t.series}</b><span>Series</span></div>
        <div class="kpi"><b>${Math.round(t.elo)}</b><span>Elo</span></div>
        <div class="kpi"><b>${pct(t.side.blue[1], t.side.blue[0])}% / ${pct(t.side.red[1], t.side.red[0])}%</b><span>Blue / red win</span></div>
        <button class="btn primary" id="prep">Prep draft vs ${esc(t.name)} →</button>
      </div>
    </div>
    <h3 style="margin-bottom:8px">What repeats, with evidence</h3>
    <section class="insights">${insights || `<p class="muted">Not enough games for insights.</p>`}</section>
    <div class="grid-2">
      <section class="panel"><h3>Champion priorities</h3>
        <table><thead><tr><th>Champion</th><th class="r">Pick rate</th><th class="r">Games</th><th class="r">Win</th><th class="r">G1</th><th class="r">G3-5</th></tr></thead><tbody>${pickRows}</tbody></table>
      </section>
      <section class="panel stack"><h3>Fearless: how the series changes them</h3>${fearlessChart}</section>
      <section class="panel"><h3>Bans they make (phase 1)</h3>${banList(t.bansByPhase1, "Champion")}</section>
      <section class="panel"><h3>Bans teams spend on them</h3>${banList(t.bansAgainst, "Champion")}</section>
      <section class="panel stack"><h3>Macro context</h3>${macro}</section>
      <section class="panel"><h3>Recent drafts</h3><div class="recent">${recent}</div></section>
    </div>`;

  app.querySelector("#scout-team").addEventListener("change", (e) => { ui.scoutTeam = e.target.value; render(); });
  app.querySelector("#prep").addEventListener("click", () => {
    if (t.id === series.ourTeam) { toast("That is your own team - pick an opponent."); return; }
    series = E.newSeries({ ourTeam: series.ourTeam, opponent: t.id, mode: series.mode, bestOf: series.bestOf });
    save();
    ui.tab = "draft";
    render();
  });
}

// ------------------------------------------------------------------ draft view

function sideCard(side) {
  const game = E.currentGame(series);
  const team = E.teamOnSide(series, game, side);
  const step = E.currentStep(pack, game);
  const bans = E.actionsOf(pack, game, side, "ban");
  const picks = E.actionsOf(pack, game, side, "pick");
  const roles = E.assignRoles(pack, picks);
  const activeBan = step && step.side === side && step.type === "ban" ? bans.length : -1;
  const activePick = step && step.side === side && step.type === "pick" ? picks.length : -1;
  return `<section class="side-card ${side}">
    <h2><span>${esc(teamName(team))}</span><span class="small muted">${side.toUpperCase()}</span></h2>
    <div class="who">${team === series.ourTeam ? "Your team" : "Opponent"} · Elo ${Math.round(pack.teams[team].elo)}</div>
    <h3>Bans</h3>
    <div class="bans">${[0, 1, 2, 3, 4].map((i) => `<div class="ban-slot ${bans[i] ? "filled" : ""} ${i === activeBan ? "slot-active" : ""}">${esc(bans[i] || "")}</div>`).join("")}</div>
    <h3>Picks</h3>
    <div class="picks">${[0, 1, 2, 3, 4].map((i) => picks[i]
      ? `<div class="pick-slot">${tile(picks[i])}<span>${esc(picks[i])}</span><span class="role">${esc(roles[picks[i]] || "")}</span></div>`
      : `<div class="pick-slot ${i === activePick ? "slot-active" : ""}"><span class="muted small">${i === activePick ? "picking…" : ""}</span></div>`).join("")}</div>
  </section>`;
}

function recPanel() {
  const game = E.currentGame(series);
  const step = E.currentStep(pack, game);
  if (!step) return "";
  const ours = E.teamOnSide(series, game, step.side) === series.ourTeam;
  if (!ours) {
    const preds = E.predictOpponent(pack, series, 6);
    return `<section class="panel stack" style="gap:10px">
      <h3>Likely ${esc(teamName(series.opponent))} ${step.type} (click to record what they did)</h3>
      <div class="recs">${preds.map((p) => `
        <button class="rec" data-lock="${esc(p.champ)}">
          <div class="top">${tile(p.champ)}<span class="name">${esc(p.champ)}</span><span class="score">${Math.round(p.probability * 100)}%</span></div>
          <div class="parts"><i style="width:${Math.round(p.probability * 100)}%;background:var(--red)"></i></div>
        </button>`).join("")}</div>
      <p class="small muted">${step.type === "pick" ? "Based on their pick history, smoothed toward league rates; Fearless games 3+ weight their late-series habits." : "Based on their ban habits and what you usually pick."}</p>
    </section>`;
  }
  const recs = step.type === "ban" ? E.recommendBans(pack, series, 6) : E.recommendPicks(pack, series, 6);
  const maxScore = Math.max(...recs.map((r) => Math.max(r.score, 0.0001)));
  return `<section class="panel stack" style="gap:10px">
    <h3>Recommended ${step.type}s for ${esc(teamName(series.ourTeam))} <span class="muted">(Enter locks #1)</span></h3>
    <div class="recs">${recs.map((r, i) => {
      const parts = Object.entries(r.parts).filter(([, v]) => v > 0);
      const sum = parts.reduce((s, [, v]) => s + v, 0) || 1;
      return `<button class="rec" data-lock="${esc(r.champ)}" ${i === 0 ? 'data-first="1"' : ""}>
        <div class="top">${tile(r.champ)}<span class="name">${esc(r.champ)}</span>${r.role ? `<span class="chip">${esc(r.role)}</span>` : ""}<span class="score">${(r.score / maxScore * 100).toFixed(0)}</span></div>
        <div class="parts" title="${esc(parts.map(([k, v]) => `${k} ${(100 * v / sum).toFixed(0)}%`).join(", "))}">${parts.map(([k, v]) => `<i style="width:${(100 * v / sum).toFixed(1)}%;background:${PART_COLORS[k] || "var(--accent)"}"></i>`).join("")}</div>
        <ul>${r.reasons.slice(0, 3).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      </button>`;
    }).join("")}</div>
    <p class="small muted">Bar colours: ${step.type === "ban" ? "red = chance they pick it, green = their win-rate lift on it, purple = league strength" : "blue = your comfort, green = your form on it, purple = league strength, amber = matchup vs their picks, pink = synergy, red = denies them (Fearless)"}.</p>
  </section>`;
}

function poolPanel() {
  const game = E.currentGame(series);
  const step = E.currentStep(pack, game);
  const taken = E.takenThisGame(game);
  const actingTeam = step ? E.teamOnSide(series, game, step.side) : null;
  const locked = actingTeam ? E.lockedFor(pack, series, actingTeam) : new Map();
  const ourLocked = E.lockedFor(pack, series, series.ourTeam);
  const q = ui.search.trim().toLowerCase();
  const champs = Object.keys(pack.championRoles).filter((c) =>
    (!q || c.toLowerCase().includes(q)) && (ui.role === "all" || (pack.championRoles[c] || []).includes(ui.role)));
  return `<section class="panel stack" style="gap:10px">
    <div class="pool-tools">
      <input type="search" id="search" placeholder="Search champion" value="${esc(ui.search)}" aria-label="Search champion">
      <div class="role-filter row" style="gap:4px">${["all", ...E.ROLES].map((r) => `<button data-role="${r}" aria-pressed="${ui.role === r}">${r}</button>`).join("")}</div>
      <span class="small muted" style="margin-left:auto">${ourLocked.size} champions burned for you this series</span>
    </div>
    <div class="pool">${champs.map((c) => {
      const usedIn = locked.get(c) || ourLocked.get(c);
      const disabled = !step || taken.has(c) || (step.type === "pick" && locked.has(c));
      return `<button class="champ" data-lock="${esc(c)}" ${disabled ? "disabled" : ""} title="${esc(c)}${usedIn ? ` - used in game ${usedIn}` : ""}">
        ${usedIn ? `<span class="lock">G${usedIn}</span>` : ""}${tile(c)}<span class="name">${esc(c)}</span></button>`;
    }).join("")}</div>
  </section>`;
}

function renderDraft() {
  const game = E.currentGame(series);
  const step = E.currentStep(pack, game);
  const gNo = E.gameNumber(series);
  const timeline = E.winTimeline(pack, series);
  const p = timeline[timeline.length - 1];
  const teamOpts = (sel, exclude) => teamsSorted().filter((t) => t.id !== exclude)
    .map((t) => `<option value="${esc(t.id)}" ${t.id === sel ? "selected" : ""}>${esc(t.name)}</option>`).join("");
  const wins = series.games.filter((g) => g.result === "win").length;
  const losses = series.games.filter((g) => g.result === "loss").length;

  let banner;
  if (step) {
    const team = E.teamOnSide(series, game, step.side);
    banner = `<div class="step-banner ${step.side}">
      <div><div class="label">Game ${gNo} · step ${step.step}/20 · phase ${step.phase}</div>
        <div class="what">${esc(teamName(team))} ${step.type.toUpperCase()}${team === series.ourTeam ? " (you)" : ""}</div></div>
      <div class="winprob"><div><div class="big">${Math.round(p * 100)}%</div><div class="cap">your win chance</div></div>${sparkline(timeline)}</div>
    </div>`;
  } else {
    const over = E.seriesOver(series) || series.games.length >= series.bestOf && game.result;
    banner = `<div class="step-banner"><div><div class="label">Game ${gNo} draft complete</div>
      <div class="what">Projected ${Math.round(p * 100)}% for ${esc(teamName(series.ourTeam))}</div></div>
      <div class="winprob">${sparkline(timeline)}</div></div>
      ${game.result ? "" : `<div class="done">
        <span>Record the result to carry Fearless locks into game ${gNo + 1}:</span>
        <label class="field">Your side next game<select id="next-side"><option value="">loser picks (default)</option><option value="blue">blue</option><option value="red">red</option></select></label>
        <button class="btn good" data-result="win">We won</button><button class="btn bad" data-result="loss">We lost</button></div>`}
      ${over ? `<div class="done"><b>Series ${wins > losses ? "won" : "lost"} ${wins}-${losses}.</b> <button class="btn" id="new-series">New series</button></div>` : ""}`;
  }

  app.innerHTML = `
    <div class="setup">
      <label class="field">Your team<select id="our-team">${teamOpts(series.ourTeam)}</select></label>
      <label class="field">Opponent<select id="opp-team">${teamOpts(series.opponent, series.ourTeam)}</select></label>
      <label class="field">Format<select id="best-of">${[1, 3, 5].map((b) => `<option value="${b}" ${b === series.bestOf ? "selected" : ""}>Best of ${b}</option>`).join("")}</select></label>
      <label class="field">Fearless<select id="mode">${[["hard", "Hard (both teams)"], ["soft", "Soft (own picks)"], ["off", "Off"]].map(([v, l]) => `<option value="${v}" ${v === series.mode ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="field">Your side (G${gNo})<select id="our-side" ${game.actions.length ? "disabled" : ""}>${["blue", "red"].map((s) => `<option ${s === game.ourSide ? "selected" : ""}>${s}</option>`).join("")}</select></label>
      <button class="btn" id="undo" ${game.actions.length ? "" : "disabled"}>Undo</button>
      <button class="btn" id="reset">Restart series</button>
      <button class="btn" id="export">Export JSON</button>
      <button class="btn" id="scout-opp">Scout ${esc(teamName(series.opponent))}</button>
    </div>
    <div class="series-strip">${series.games.map((g, i) => `<span class="series-game ${i === series.games.length - 1 ? "current" : ""}">G${i + 1} · ${g.ourSide}${g.result ? `<span class="res ${g.result}">${g.result === "win" ? "W" : "L"}</span>` : ""}</span>`).join("")}
      <span class="series-game">Score ${wins}-${losses} · ${series.mode === "off" ? "standard draft" : `${series.mode} Fearless`}</span></div>
    <div class="board">
      ${sideCard("blue")}
      <div class="center">${banner}${recPanel()}${poolPanel()}</div>
      ${sideCard("red")}
    </div>`;
  bindDraft();
}

function bindDraft() {
  const $ = (s) => app.querySelector(s);
  const restart = (patch) => {
    series = E.newSeries({ ourTeam: series.ourTeam, opponent: series.opponent, mode: series.mode, bestOf: series.bestOf, ...patch });
    if (series.opponent === series.ourTeam) series.opponent = defaultOpponent(series.ourTeam);
    ui.scoutTeam = series.opponent;
    save(); render();
  };
  $("#our-team").addEventListener("change", (e) => restart({ ourTeam: e.target.value }));
  $("#opp-team").addEventListener("change", (e) => restart({ opponent: e.target.value }));
  $("#best-of").addEventListener("change", (e) => restart({ bestOf: +e.target.value }));
  $("#mode").addEventListener("change", (e) => { series.mode = e.target.value; save(); render(); });
  $("#our-side").addEventListener("change", (e) => { E.currentGame(series).ourSide = e.target.value; save(); render(); });
  $("#undo").addEventListener("click", () => { E.undo(series); save(); render(); });
  $("#reset").addEventListener("click", () => restart({}));
  $("#scout-opp").addEventListener("click", () => { ui.scoutTeam = series.opponent; ui.tab = "scout"; render(); });
  $("#export").addEventListener("click", exportSeries);
  const ns = $("#new-series");
  if (ns) ns.addEventListener("click", () => restart({}));
  app.querySelectorAll("[data-result]").forEach((b) => b.addEventListener("click", () => {
    const side = ($("#next-side") || {}).value || undefined;
    E.finishGame(series, b.dataset.result, side);
    save(); render();
  }));
  app.querySelectorAll("[data-lock]").forEach((b) => b.addEventListener("click", () => lock(b.dataset.lock)));
  app.querySelectorAll("[data-role]").forEach((b) => b.addEventListener("click", () => { ui.role = b.dataset.role; render(); }));
  const search = $("#search");
  search.addEventListener("input", (e) => {
    ui.search = e.target.value;
    const pos = e.target.selectionStart;
    render();
    const s2 = app.querySelector("#search");
    s2.focus();
    s2.setSelectionRange(pos, pos);
  });
}

function lock(champ) {
  try {
    E.lockAction(pack, series, champ);
    ui.search = "";
    save();
    render();
  } catch (err) {
    toast(err.message);
  }
}

function exportSeries() {
  const game = E.currentGame(series);
  const data = {
    tool: "Fearless Draft Lab", exportedAt: new Date().toISOString(), dataSource: pack.meta.source,
    ourTeam: teamName(series.ourTeam), opponent: teamName(series.opponent), mode: series.mode, bestOf: series.bestOf,
    games: series.games.map((g, i) => ({
      game: i + 1, ourSide: g.ourSide, result: g.result,
      draft: g.actions.map((c, k) => ({ step: k + 1, side: pack.draftOrder[k].side, type: pack.draftOrder[k].type, champion: c })),
      winProbability: Math.round(E.winProbability(pack, series, g) * 1000) / 1000,
    })),
    currentStep: E.currentStep(pack, game),
  };
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `series-${teamName(series.ourTeam)}-vs-${teamName(series.opponent)}.json`.replace(/[^\w.-]+/g, "_");
  a.click();
  URL.revokeObjectURL(a.href);
}

// ------------------------------------------------------------------ method view

function renderMethod() {
  const m = pack.meta;
  const ev = pack.model.eval;
  app.innerHTML = `<div class="method stack">
    <section class="panel stack"><h2>Data in this pack</h2>
      <p>${m.source === "mock"
        ? "<b>Synthetic demo data.</b> Fictional teams and players generated in the official GRID event format so the app runs without the licensed dataset. Numbers here say nothing about real teams."
        : "Official GRID esports data from the Sky's The Limit 2026 starter repository, parsed locally. The raw data is never committed to this repository."}</p>
      <div class="kpis">
        <div class="kpi"><b>${m.games}</b><span>Games</span></div>
        <div class="kpi"><b>${m.series}</b><span>Series</span></div>
        <div class="kpi"><b>${Object.keys(pack.teams).length}</b><span>Teams</span></div>
        <div class="kpi"><b>${m.gamesWithDraftOrder}</b><span>With full draft order</span></div>
        <div class="kpi"><b>${esc(m.dateRange.join(" → "))}</b><span>Dates</span></div>
      </div>
      <p class="small muted">Events: ${esc(m.events.join(", "))}. Patches: ${esc(m.patches.join(", "))}. Built ${esc(m.generatedAt)}.</p>
    </section>
    <section class="panel stack"><h2>Win-probability model</h2>
      <pre>P(blue wins) = sigmoid(${pack.model.intercept} + ${pack.model.wElo} × (Elo_blue − Elo_red)/400 + ${pack.model.wDraft} × (Σ champ_blue − Σ champ_red))
champ = logit((wins + ${pack.model.priorGames}·0.5) / (games + ${pack.model.priorGames}))   // win rate shrunk toward 50%</pre>
      ${ev ? `<table><thead><tr><th>Held-out test (last 20% of games, chronological)</th><th class="r">Log loss</th><th class="r">Accuracy</th></tr></thead><tbody>
        <tr><td>Always predict training base rate</td><td class="r">${ev.baselineLogloss}</td><td class="r">-</td></tr>
        <tr><td>Elo only</td><td class="r">${ev.eloOnlyLogloss}</td><td class="r">${Math.round(ev.eloOnlyAccuracy * 100)}%</td></tr>
        <tr><td><b>Elo + draft (this app)</b></td><td class="r"><b>${ev.logloss}</b></td><td class="r"><b>${Math.round(ev.accuracy * 100)}%</b></td></tr>
      </tbody></table><p class="small muted">Train ${ev.nTrain} games / test ${ev.nTest} games. Champion strengths for test games use training-period games only; training features leave each game's own result out.</p>` : "<p>Not enough games to evaluate.</p>"}
    </section>
    <section class="panel stack"><h2>How recommendations are scored</h2>
      <p><b>Bans</b>: probability the opponent plays the champion (their history smoothed toward league pick rate; in games 3-5 half the weight comes from their late-series picks) × (1 + 2.5 × their win-rate lift on it), plus a small league-strength term. Champions they can no longer pick under Fearless, or that no longer fit their open roles, are skipped.</p>
      <p><b>Picks</b>: weighted sum of your comfort (pick probability), your form on it, league strength, average matchup log-odds against their locked picks, synergy with your picks, and a <i>deny</i> term: in hard Fearless, picking a champion the opponent loves removes it from them for every remaining game, so its weight grows with the games left. Every card shows the parts and the sample behind them.</p>
      <p><b>Fearless rules</b>: hard = a champion picked by either team is unavailable to both for the rest of the series (LCK/LEC/LCS style); soft = each team cannot repeat its own picks; off = normal tournament draft.</p>
    </section></div>`;
}

// ------------------------------------------------------------------ shell

function render() {
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === ui.tab)));
  if (ui.tab === "scout") renderScout();
  else if (ui.tab === "method") renderMethod();
  else renderDraft();
}

document.addEventListener("keydown", (e) => {
  if (ui.tab !== "draft" || e.key !== "Enter" || e.target.tagName === "SELECT") return;
  const first = app.querySelector("[data-first]");
  if (first) { e.preventDefault(); lock(first.dataset.lock); }
});
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => { ui.tab = b.dataset.tab; render(); }));

async function loadPack() {
  for (const url of ["data/pack.json", "data/demo-pack.json"]) {
    try {
      const res = await fetch(url, { cache: "no-store" });
      if (res.ok) return await res.json();
    } catch { /* try next */ }
  }
  throw new Error("No scouting pack found. Run: python -m draftlab build");
}

loadPack().then((p) => {
  pack = p;
  const badge = document.getElementById("source-badge");
  badge.textContent = pack.meta.source === "mock" ? "Demo data · fictional teams" : `GRID data · ${pack.meta.games} games`;
  badge.className = `badge ${pack.meta.source === "mock" ? "mock" : "grid"}`;
  const ours = pack.meta.ourTeam || Object.keys(pack.teams)[0];
  series = restore() || E.newSeries({ ourTeam: ours, opponent: defaultOpponent(ours), mode: "hard", bestOf: 5 });
  ui.scoutTeam = series.opponent;
  render();
}).catch((err) => { app.innerHTML = `<p class="loading">${esc(err.message)}</p>`; });
