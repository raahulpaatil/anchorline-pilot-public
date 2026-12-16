"use strict";
const $ = s => document.querySelector(s);
const NAMES_OK = ["karthik", "family", "anand"];
const view = window.ANCHORLINE_VIEW || (() => {   // /karthik (Vercel rewrite), or ?v=karthik, or #karthik: works on any static host
  const c = [location.pathname.replace(/\//g, ""), new URLSearchParams(location.search).get("v"), location.hash.slice(1)];
  return c.find(x => NAMES_OK.includes(x)) || "karthik";
})();
const fmt = (n, d = 2) => n == null ? "–" : Number(n).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
const usd = (n, d = 2) => n == null ? "–" : (n < 0 ? "−$" : "$") + fmt(Math.abs(n), d);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const safeUrl = u => /^https?:\/\//.test(u || "") ? u : "#";
const IST = {timeZone: "Asia/Kolkata"};
const ago = iso => iso ? new Date(iso).toLocaleString("en-GB", {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", ...IST}) + " IST" : "–";
const dayOf = iso => iso ? new Date(iso + (String(iso).length <= 10 ? "T00:00:00Z" : "")).toLocaleDateString("en-GB", {day: "numeric", month: "short", timeZone: "UTC"}) : "–";
/* a change: sign and triangle say direction, colour says good or bad, zero is grey and unmarked */
const delta = (n, d = 2, pre = "", suf = "") => {
  if (n == null) return `<span class="flat">–</span>`;
  const z = Math.abs(n) < Math.pow(10, -d) / 2;
  if (z) return `<span class="flat">${pre}${fmt(0, d)}${suf}</span>`;
  return `<span class="${n > 0 ? "up" : "down"}">${n > 0 ? "▲ +" : "▼ −"}${pre}${fmt(Math.abs(n), d)}${suf}</span>`;
};
const cell = (label, value, note = "", lead = false) =>
  `<div class="cell${lead ? " lead" : ""}"><div class="l">${label}</div><div class="v">${value}</div>${note ? `<div class="n">${note}</div>` : ""}</div>`;
const strip = (cells) => `<div class="strip" style="--n:${cells.length}">${cells.join("")}</div>`;

/* charts are drawn by charts.js after the markup is in place */
let pending = [];
const chartSlot = (spec, emptyText) => {
  if (spec.kind === "line" && spec.pts.length < 2) return `<div class="empty">${emptyText}</div>`;
  if (spec.kind === "bars" && !spec.rows.length) return `<div class="empty">${emptyText}</div>`;
  pending.push(spec); return `<div class="chart" data-slot="${pending.length - 1}"></div>`;
};
function drawCharts() {
  document.querySelectorAll(".chart[data-slot]").forEach(el => {
    const s = pending[+el.dataset.slot]; if (!s || !window.Charts) return;
    el.innerHTML = "";
    if (s.kind === "line") {
      const labels = s.pts.map(p => new Date(p.at).toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", ...IST}));
      const vals = s.pts.map(p => p[s.key]).concat(s.ref ? [s.ref.value] : []), lo = Math.min(...vals), hi = Math.max(...vals), pad = Math.max((hi - lo) * 0.3, hi * 0.0015);
      Charts.line(el, {labels, series: [{name: s.name, values: s.pts.map(p => p[s.key])}], format: v => usd(v), tickFormat: v => "$" + fmt(v, 0), height: s.height || 236,
        min: lo - pad, max: hi + pad, reference: s.ref});
    } else {
      Charts.bars(el, {labels: s.rows.map(r => r.day.slice(5)), values: s.rows.map(r => r.total_usd), format: v => usd(v, 3), tickFormat: v => "$" + fmt(v, Math.min(6, Math.max(3, Math.ceil(-Math.log10(Math.max(...s.rows.map(r => r.total_usd)) || 1)) + 1))), height: 150, highlight: s.rows.length - 1});
    }
  });
}

/* the road to 20: one slot per required finished trade; blue = finished, outlined = open, grey = still to come */
function road(d) {
  const t = d.stats.target, tr = d.trades.filter(x => x.status !== "cancelled");
  const done = tr.filter(x => x.status === "completed"), live = tr.filter(x => x.status !== "completed");
  const n = Math.max(t, done.length + live.length);
  const slot = (x, cls) => `<li class="${cls}" title="${esc(x.symbol)}"><b>${esc(x.symbol)}</b><span class="num">${cls === "done" ? `${x.pnl >= 0 ? "+" : "−"}$${fmt(Math.abs(x.pnl), 0)}` : "open"}</span></li>`;
  const items = [...done.map(x => slot(x, "done")), ...live.map(x => slot(x, "live"))];
  while (items.length < n) items.push(`<li aria-hidden="true"></li>`);
  return `<ol class="road" aria-label="${done.length} of ${t} required trades finished">${items.join("")}</ol>
   <div class="key"><span><i class="d"></i>Finished ${done.length}</span><span><i class="o"></i>Open ${live.length}</span><span><i></i>To go ${Math.max(0, t - done.length)}</span></div>`;
}

const LAB = {trading_enabled: "New trades", cash_floor_pct: "Cash kept in reserve", max_position_pct: "Largest single stock", target_position_pct: "Size of each trade",
  stop_loss_pct: "Stop-loss", take_profit_pct: "Take-profit", max_hold_trading_days: "Longest hold", max_new_entries_per_day: "New trades per day",
  blocked_symbols_add: "Never trade", blocked_symbols: "Never trade", min_price: "Lowest share price"};
const lv = (k, v) => k === "trading_enabled" ? (v ? "on" : "paused") : Array.isArray(v) ? v.join(", ") : k === "max_hold_trading_days" ? `${v} trading day${v === 1 ? "" : "s"}` : k === "min_price" ? "$" + v : k.endsWith("_pct") ? v + "%" : v;
const plainChanges = json => { try { const o = JSON.parse(json); const r = Object.entries(o).map(([k, v]) => `${LAB[k] || k}: ${lv(k, v)}`); return r.length ? r.join(" · ") : "No rule recognised"; } catch (e) { return esc(json); } };
const CAP = 7;
function capped(rows, render, cols) {
  const body = rows.map((r, i) => render(r, i >= CAP)).join("");
  const more = rows.length > CAP ? `<button class="more" type="button" data-more="${rows.length}">Show all ${rows.length}</button>` : "";
  return {body, more};
}
function tradeRows(trades) {
  if (!trades.length) return `<tr><td colspan="6"><div class="empty">No trades yet. A quiet day is allowed: the system only trades on a verified catalyst.</div></td></tr>`;
  return trades.map(t => {
    const pill = t.status === "completed" ? "" : ` <span class="pill open">${esc(t.status.replace(/_/g, " "))}</span>`;
    return `<tr class="row item" tabindex="0" aria-expanded="false" data-id="${t.id}"><td class="id num c-id">${t.id}</td><td class="c-stock"><b>${esc(t.symbol)}</b>${pill}</td>
     <td class="r num c-buy" data-l="Bought at">${t.entry_price ? usd(t.entry_price) : "–"}</td><td class="r num c-sell" data-l="Sold at">${t.exit_price ? usd(t.exit_price) : "–"}</td>
     <td class="r num c-res">${t.pnl == null ? `<span class="flat">–</span>` : `${delta(t.pnl, 2, "$")}<span class="s sub" style="display:block;font-size:12px">${fmt(t.pnl_pct)}%</span>`}</td>
     <td class="c-news"><a class="news" href="${esc(safeUrl(t.news_url))}" target="_blank" rel="noopener">${esc(t.news_title)}</a></td></tr>
     <tr class="why" id="d${t.id}" hidden><td></td><td colspan="5"><dl>
      <dt>Catalyst score</dt><dd class="num">${t.catalyst_score == null ? "–" : fmt(t.catalyst_score)} <span class="sub">(bar at entry ${t.min_score == null ? "–" : fmt(t.min_score)})</span></dd>
      <dt>Liquidity</dt><dd>${esc(t.liquidity_note || "–")}</dd><dt>Why</dt><dd>${esc(t.reason)}</dd>
      <dt>News published</dt><dd>${esc(t.news_published_at)} · source ${esc(t.source_id)}</dd>
      ${t.exit_reason ? `<dt>Exit</dt><dd>${esc(t.exit_reason)}</dd>` : ""}
      <dt>Broker orders</dt><dd><code>${esc(t.entry_order_id)}</code> / <code>${esc(t.exit_order_id || "–")}</code></dd></dl></td></tr>`;
  }).join("");
}
const trustCell = t => `<div class="trust"><span class="t"><i style="width:${(t * 100).toFixed(0)}%"></i></span><span class="num">${fmt(t)}</span></div>`;
const ORDER = {followed: 0, candidate: 1, dropped: 2};

const HOW = `<ol class="how"><li><b>Pick a trade below</b>Select its row to see the full written reason and the scores.</li><li><b>Open its news link</b>It opens without a login and was published before the buy.</li><li><b>Compare the facts</b>The detail shows the publish time, the entry time and the broker order numbers.</li></ol>`;
function karthik(d) {
  const s = d.stats, today = d.costs.at(-1), tot = d.costs.reduce((a, c) => a + c.total_usd, 0), runs = d.costs.reduce((a, c) => a + c.runs, 0);
  const src = capped([...d.sources].sort((a, b) => (ORDER[a.status] ?? 1) - (ORDER[b.status] ?? 1)), (x, h) =>
    `<tr class="item${h ? " extra" : ""}"${h ? " hidden" : ""}><td class="s-name">${esc(x.name)}</td><td class="s-status"><span class="pill ${x.status === "followed" ? "on" : x.status === "dropped" ? "off" : ""}">${esc(x.status)}</span></td><td class="r s-trust" data-l="Trust">${trustCell(x.trust)}</td><td class="sub s-basis">${esc(x.status_reason)}${x.trades_n ? ` · ${x.trades_n} closed` : ""}</td></tr>`);
  const exc = capped(d.excluded, (x, h) =>
    `<tr class="item${h ? " extra" : ""}"${h ? " hidden" : ""}><td class="x-sym"><b>${esc(x.symbol)}</b></td><td class="r num x-score" data-l="Score">${fmt(x.score)}</td><td class="x-why">${esc(x.exclusion)}</td><td class="x-news"><a class="news" href="${esc(safeUrl(x.url))}" target="_blank" rel="noopener">${esc(x.title)}</a></td></tr>`);
  const c = d.conditions;
  return {
    title: "Every trade, and why",
    sub: `${s.completed} of ${s.target} required trades finished, ${s.open} open now. Window ${dayOf(d.window[0])} to ${dayOf(d.window[1])}. A trade counts only when the buy and the sell both filled at the broker.`,
    body: strip([
      cell("Portfolio value", usd(s.equity), `started at $100,000.00`, true),
      cell("Return", delta(s.return_pct, 2, "", "%"), `realised ${usd(s.realised_pnl)}`),
      cell("Finished trades", `${s.completed}<span class="sub"> of ${s.target}</span>`, `${s.open} open now`),
      cell("Cost today", today ? usd(today.total_usd, 3) : "–", today ? `${today.runs} runs · ${today.api_calls} API calls` : "no runs yet")]) + HOW +
    `<div class="grid"><div class="card fillbox"><div class="head"><h2>Portfolio value</h2><span>from $100,000.00</span></div>
      ${chartSlot({kind: "line", pts: d.curve, key: "equity", name: "Portfolio value", ref: {value: 100000, label: "Start $100,000"}}, "The curve appears once the system has taken its first snapshots.")}</div>
     <div class="card"><div class="head"><h2>Road to 20 finished trades</h2><span>${Math.max(0, s.target - s.completed)} to go</span></div>${road(d)}</div></div>
     <div class="card" style="margin-bottom:var(--gap)"><div class="head"><h2>Trades</h2><span>Select a row for the full reason</span></div>
      <div class="scroll"><table class="cards"><thead><tr><th>#</th><th>Stock</th><th class="r">Bought at</th><th class="r">Sold at</th><th class="r">Result</th><th>News behind it</th></tr></thead><tbody>${tradeRows(d.trades)}</tbody></table></div></div>
     <div class="grid"><div class="card"><div class="head"><h2>News sources</h2><span>${d.sources.filter(x => x.status === "followed").length} followed · ${d.sources.filter(x => x.status === "dropped").length} dropped</span></div>
       <div class="scroll"><table class="cards"><thead><tr><th>Source</th><th>Status</th><th class="r">Trust</th><th>Basis</th></tr></thead><tbody>${src.body}</tbody></table></div>${src.more}
       <p class="note">Trust falls when a source's news leads to a losing trade; a source whose trust falls too far is dropped.</p></div>
      <div class="stack"><div class="card"><div class="head"><h2>Changes to the conditions</h2><span>from Karthik's emails</span></div>
       ${d.directives.length ? `<ul class="list">${d.directives.map(x => `<li><div><b>${esc(x.subject || "Email")}</b><span class="s">${ago(x.at)} · from ${esc(x.from_addr)}</span><span class="s" style="color:var(--text)">${esc(plainChanges(x.changes))}</span>${x.note !== "[]" ? `<span class="s down">Not understood, not acted on: ${esc((() => { try { return JSON.parse(x.note).join("; "); } catch (e) { return x.note; } })())}</span>` : ""}</div></li>`).join("")}</ul>` : `<div class="empty">None received yet.</div>`}
       <h2 style="margin:16px 0 4px">Rules in force</h2>
       <div class="kv"><span>Largest stock</span><b class="num">${c.max_position_pct}%</b></div><div class="kv"><span>Hold at most</span><b class="num">${c.max_hold_trading_days} trading days</b></div>
       <div class="kv"><span>Cash floor</span><b class="num">${c.cash_floor_pct}%</b></div><div class="kv"><span>Trading</span><b>${c.trading_enabled ? "on" : "paused"}</b></div>
       <div class="kv"><span>Catalyst bar</span><b class="num">${fmt(c.min_signal_score)}</b></div></div>
       <div class="card"><div class="head"><h2>Evening reports sent</h2></div>${d.reports.length ? `<ul class="list">${d.reports.map(r => `<li><div>${esc(r.subject)}<span class="s">${esc(r.day)}</span></div><span class="sub num" style="white-space:nowrap">${ago(r.sent_at)}</span></li>`).join("")}</ul>` : `<div class="empty">None yet. The first goes out before the 09:30 ET open.</div>`}</div></div></div>
     <div class="grid${d.excluded.length ? "" : " top"}"><div class="card"><div class="head"><h2>Names excluded, and the rule that failed</h2><span>${d.excluded.length} names</span></div>
       <p class="note" style="margin:0 0 12px">Liquidity rule: ${esc(d.liquidity_rule)}. Also required: the article link opens logged out, and the stock is tradable and fractionable.</p>
       ${d.excluded.length ? `<div class="scroll"><table class="cards"><thead><tr><th>Stock</th><th class="r">Score</th><th>Why excluded</th><th>News</th></tr></thead><tbody>${exc.body}</tbody></table></div>${exc.more}` : `<div class="empty">Nothing excluded yet.</div>`}</div>
      <div class="card"><div class="head"><h2>Cost of running it, per day</h2><span>${usd(tot, 3)} so far</span></div>
        ${chartSlot({kind: "bars", rows: d.costs}, "No runs recorded yet.")}
        <p class="note">Runner time at GitHub's list price ($0.008/min, free on a public repo), hosting $0, no AI model calls. From ${runs} recorded runs.</p></div></div>`};
}
function family(d) {
  return {
    title: esc(d.family), sub: "This view shows this family's share only: exactly 1/14 of the portfolio.",
    body: strip([
      cell("Value of your share", usd(d.value), `started at ${usd(d.start_value)}`, true),
      cell("Gain since the pilot began", `${delta(d.gain, 2, "$")}`, `${delta(d.return_pct, 2, "", "%")} on ${usd(d.start_value)}`),
      cell("Cash in your share", usd(d.cash), "settled cash")]) +
    `<div class="grid top"><div class="card"><div class="head"><h2>Value of your share</h2><span>from ${usd(d.start_value)}</span></div>
      ${chartSlot({kind: "line", pts: d.curve, key: "value", name: "Value of your share", ref: {value: d.start_value, label: "Start"}}, "The curve appears once the system has taken its first snapshots.")}</div>
     <div class="card"><div class="head"><h2>Your share</h2></div><div class="big">${fmt(d.share_pct, 4)}%</div>
      <p class="note" style="margin:4px 0 12px">One of 14 equal family shares of the portfolio.</p>
      <div class="kv"><span>Trades finished</span><b class="num">${d.completed}</b></div><div class="kv"><span>Positions open</span><b class="num">${d.open}</b></div></div></div>`};
}
function anand(d) {
  const s = d.stats;
  return {
    title: "How the portfolio is doing", sub: `The portfolio is worth ${usd(s.equity)}, ${s.equity >= 100000 ? "up" : "down"} ${Math.abs(s.return_pct).toFixed(2)}% since the start. ${s.completed} of ${s.target} required trades are finished and ${s.open} ${s.open === 1 ? "is" : "are"} open. Everything here is paper money.`,
    body: strip([
      cell("Portfolio value", usd(s.equity), "started at $100,000.00", true),
      cell("Return since the start", delta(s.return_pct, 2, "", "%"), `${delta(s.equity - 100000, 2, "$")} on $100,000.00`),
      cell("Finished trades", `${s.completed}<span class="sub"> of ${s.target}</span>`, "needed before the committee can judge"),
      cell("Trades that made money", s.win_rate == null ? `<span class="flat">–</span>` : `${Math.round(s.win_rate * s.completed / 100)}<span class="sub"> of ${s.completed}</span>`, s.win_rate == null ? "none finished yet" : s.completed < 5 ? "too few to read a pattern yet" : "of finished trades")]) +
    `<div class="grid top"><div class="card"><div class="head"><h2>Portfolio value</h2><span>from $100,000.00</span></div>
      ${chartSlot({kind: "line", pts: d.curve, key: "equity", name: "Portfolio value", ref: {value: 100000, label: "Start $100,000"}}, "The curve appears once the system has taken its first snapshots.")}</div>
     <div class="card"><div class="head"><h2>Latest finished trades</h2><span>${s.open} open now</span></div>${d.recent.length ? `<ul class="list">${d.recent.map(t => `<li><div><b>${esc(t.symbol)}</b><span class="s">${esc(t.exit_reason)}</span></div><span class="num">${delta(t.pnl, 2, "$")}</span></li>`).join("")}</ul>` : `<div class="empty">None finished yet.</div>`}</div></div>`};
}
/* when does the system next act? Sessions open 09:30 ET = 14:30 UTC in December, Monday to Friday, inside the pilot window. */
function sessionNote(win) {
  const now = Date.now(), W = (win || []).map(x => Date.parse(x + "T00:00:00Z"));
  for (let i = 0; i < 10; i++) {
    const day = new Date(now); day.setUTCDate(day.getUTCDate() + i); day.setUTCHours(0, 0, 0, 0);
    const dow = day.getUTCDay(), t0 = +day;
    if (dow === 0 || dow === 6 || (W.length === 2 && (t0 < W[0] || t0 > W[1]))) continue;
    const open = t0 + 14.5 * 36e5, close = t0 + 21 * 36e5;
    if (now >= open && now < close) return "US session open now";
    if (open > now) return "Next session opens " + new Date(open).toLocaleString("en-GB", {weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", ...IST}) + " IST";
  }
  return "Pilot window over";
}
function staleNote(gen) {   // runs happen 13:00-22:00 UTC on weekdays; a long silence inside that window is worth saying out loud
  const now = new Date(), age = (now - Date.parse(gen)) / 6e4, dow = now.getUTCDay(), h = now.getUTCHours();
  return age > 180 && dow > 0 && dow < 6 && h >= 15 && h < 22 ? `<div class="notice" role="status">The last update was ${Math.round(age / 60)} hours ago. The scheduled run may be delayed; the figures below are from then.</div>` : "";
}
const VIEWS = {karthik, family, anand};
const NAMES = {karthik: "Karthik", family: "Family", anand: "Mr Anand"};
const MARK = `<svg viewBox="0 0 24 24" fill="none" stroke="#ecebe8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="5" r="2"/><path d="M12 7v13M6 11h12M4 14c0 3.5 3.6 6 8 6s8-2.5 8-6"/></svg>`;

function chrome(v, demo, gen, win) {
  const nav = Object.keys(VIEWS).map(k => `<a href="/${k}" ${k === view ? 'aria-current="page"' : ""}>${NAMES[k]}</a>`).join("");
  return `<div class="col"><header class="bar"><a class="brand" href="/">${MARK}<span>Anchorline<span class="x"> Capital</span> <small>News-driven paper pilot</small></span></a><nav class="views" aria-label="Views">${nav}</nav></header>
   ${gen ? staleNote(gen) : ""}${demo ? `<div class="notice" role="status">Demo data: invented rows for a local preview. Not the real pilot.</div>` : ""}
   <div class="title"><div><h1>${v.title}</h1><p>${v.sub}</p></div>${gen ? `<span class="stamp">Updated ${ago(gen)}<br>${sessionNote(win)}</span>` : ""}</div>${v.body}
   <p class="foot">Paper trading only. Not investment advice. Refreshes by itself every two minutes; the system writes new data about every 15 minutes in market hours.</p></div>`;
}
function wire() {
  document.querySelectorAll("tr.row").forEach(r => {
    const go = () => { const w = $("#d" + r.dataset.id); w.hidden = !w.hidden; r.setAttribute("aria-expanded", String(!w.hidden)); };
    r.addEventListener("click", e => { if (e.target.closest("a")) return; go(); });
    r.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
  document.querySelectorAll("button[data-more]").forEach(b => b.addEventListener("click", () => {
    const rows = b.previousElementSibling.querySelectorAll("tr.extra"), open = rows[0] && !rows[0].hidden;
    rows.forEach(x => x.hidden = open); b.textContent = open ? `Show all ${b.dataset.more}` : "Show fewer";
  }));
}
// Each view reads only its own file (state.json = Karthik, state.family.json, state.anand.json) in the public repo, committed by the scheduled workflow.
// No keys, no server. raw.githubusercontent.com is fresh within minutes; jsDelivr is the fallback (it caches longer).
const CFG = window.ANCHORLINE || {};
const FILE = {karthik: "state.json", family: "state.family.json", anand: "state.anand.json"}[view] || "state.json";
function dataUrls() {
  const t = Date.now(), u = [];
  if (CFG.repo) {
    u.push(`https://raw.githubusercontent.com/${CFG.repo}/${CFG.branch || "main"}/data/${FILE}?t=${t}`);
    u.push(`https://cdn.jsdelivr.net/gh/${CFG.repo}@${CFG.branch || "main"}/data/${FILE}?t=${t}`);
  }
  return u;
}
async function getState() {
  // Ask every source at once and keep the newest copy: either CDN can briefly serve a stale file.
  const got = await Promise.allSettled(dataUrls().map(async u => {
    const r = await fetch(u, {cache: "no-store"});
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }));
  const ok = got.filter(g => g.status === "fulfilled").map(g => g.value);
  if (!ok.length) throw new Error("state.json unreachable");
  return ok.reduce((a, b) => (String(b.generated_at) > String(a.generated_at) ? b : a));
}
let lastGood = null;
async function load(first) {
  try {
    const all = await getState();
    const d = {...all[view], demo: all.demo, generated_at: all.generated_at};
    lastGood = all.generated_at;
    if (!first && document.querySelector("tr.why:not([hidden]), tr.extra:not([hidden])")) return;   // don't collapse what someone is reading
    document.title = `${NAMES[view] || "Dashboard"} · Anchorline Capital`;
    pending = [];
    $("#app").innerHTML = chrome((VIEWS[view] || karthik)(d), d.demo, d.generated_at, d.window);
    wire(); drawCharts();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { pending.length && drawCharts(); });
  } catch (e) {
    const note = lastGood ? `Couldn't refresh the data. Showing the copy from ${ago(lastGood)}.` : "Couldn't load the data yet. Retrying.";
    if (first || !lastGood) $("#app").innerHTML = chrome({title: NAMES[view] || "Dashboard", sub: note, body: `<div class="card"><div class="empty">${note} <button class="more" type="button" onclick="load(true)" style="margin:0 0 0 8px">Retry</button></div></div>`}, false);
  }
}
load(true); setInterval(() => load(false), 120000);
