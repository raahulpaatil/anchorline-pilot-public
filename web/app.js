"use strict";
const $ = s => document.querySelector(s);
const NAMES_OK = ["karthik", "family", "anand"];
const view = window.ANCHORLINE_VIEW || (() => {   // /karthik (Vercel rewrite), or ?v=karthik, or #karthik: works on any static host
  const c = [location.pathname.replace(/\//g, ""), new URLSearchParams(location.search).get("v"), location.hash.slice(1)];
  return c.find(x => NAMES_OK.includes(x)) || "karthik";
})();
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const fmt = (n, d = 2) => n == null ? "–" : Number(n).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
const usd = (n, d = 2) => n == null ? "–" : (n < 0 ? "−$" : "$") + fmt(Math.abs(n), d);
const sgn = (n, d = 2, p = "") => n == null ? "–" : `<span class="${n > 0 ? "pos" : n < 0 ? "neg" : ""}">${n > 0 ? "▲ +" : n < 0 ? "▼ −" : ""}${p}${fmt(Math.abs(n), d)}</span>`;
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const safeUrl = u => /^https?:\/\//.test(u || "") ? u : "#";
const ago = iso => iso ? new Date(iso).toLocaleString("en-GB", {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata"}) + " IST" : "–";

/* numbers ease up from 0 (a one-shot spring-like settle); skipped for reduced motion */
function countUp(el) {
  const to = parseFloat(el.dataset.to), d = +el.dataset.d || 0, pre = el.dataset.pre || "", suf = el.dataset.suf || "";
  if (reduce || isNaN(to)) { el.textContent = pre + fmt(to, d) + suf; return; }
  const t0 = performance.now(), dur = 900;
  (function f(t) {
    const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 4);
    el.textContent = pre + fmt(to * e, d) + suf;
    if (p < 1) requestAnimationFrame(f);
  })(t0);
}
const kpi = (l, v, note = "", extra = "") => `<div class="card kpi reveal">${`<div class="l">${l}</div>`}<div class="v">${v}</div>${note ? `<div class="n">${note}</div>` : ""}${extra}</div>`;
const num = (v, d = 2, pre = "", suf = "") => `<span class="cu" data-to="${v}" data-d="${d}" data-pre="${pre}" data-suf="${suf}">${pre}${fmt(v, d)}${suf}</span>`;

/* single-series line with crosshair + tooltip; no legend because there is one series */
function line(pts, key, label) {
  if (pts.length < 2) return `<div class="empty">The curve appears once the system has taken its first snapshots.</div>`;
  const W = 760, H = 240, L = 54, R = 12, T = 12, B = 26;
  const xs = pts.map((_, i) => L + i / (pts.length - 1) * (W - L - R));
  const v = pts.map(p => p[key]);
  let mn = Math.min(...v), mx = Math.max(...v); const pad = (mx - mn || 1) * .15; mn -= pad; mx += pad;
  const y = n => T + (1 - (n - mn) / (mx - mn)) * (H - T - B);
  const d = xs.map((x, i) => `${i ? "L" : "M"}${x.toFixed(1)},${y(v[i]).toFixed(1)}`).join(" ");
  const area = `${d} L${xs.at(-1)},${H - B} L${xs[0]},${H - B} Z`;
  const ticks = [0, .5, 1].map(f => mn + (mx - mn) * f);
  const id = "c" + Math.random().toString(36).slice(2, 7);
  const svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)} over time, from ${usd(v[0])} to ${usd(v.at(-1))}">
   <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2456d6" stop-opacity=".16"/><stop offset="1" stop-color="#2456d6" stop-opacity="0"/></linearGradient></defs>
   ${ticks.map(t => `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" stroke="#e3e0d6" stroke-width="1"/><text x="${L - 8}" y="${y(t) + 4}" text-anchor="end" font-size="11" fill="#6b7385">${usd(t, 0)}</text>`).join("")}
   <path d="${area}" fill="url(#${id})"/>
   <path class="draw" style="--len:2400" d="${d}" fill="none" stroke="#2456d6" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
   <g class="xh" style="opacity:0"><line class="xl" y1="${T}" y2="${H - B}" stroke="#121826" stroke-opacity=".25"/><circle class="xc" r="4.5" fill="#2456d6" stroke="#fff" stroke-width="2"/></g>
   <rect class="hit" x="${L}" y="0" width="${W - L - R}" height="${H}" fill="transparent"/></svg>`;
  return `<div class="chart" data-pts='${JSON.stringify(pts.map((p, i) => [xs[i], y(v[i]), p.at, v[i]]))}' data-vw="${W}">${svg}<div class="tip"></div></div>`;
}
function wireCharts() {
  document.querySelectorAll(".chart[data-pts]").forEach(c => {
    const pts = JSON.parse(c.dataset.pts), W = +c.dataset.vw, svg = c.querySelector("svg"), tip = c.querySelector(".tip");
    const g = svg.querySelector(".xh"), xl = svg.querySelector(".xl"), xc = svg.querySelector(".xc"), hit = svg.querySelector(".hit");
    const move = e => {
      const r = svg.getBoundingClientRect(), x = (e.clientX - r.left) / r.width * W;
      let b = pts[0]; for (const p of pts) if (Math.abs(p[0] - x) < Math.abs(b[0] - x)) b = p;
      g.style.opacity = 1; xl.setAttribute("x1", b[0]); xl.setAttribute("x2", b[0]); xc.setAttribute("cx", b[0]); xc.setAttribute("cy", b[1]);
      tip.innerHTML = `<b>${usd(b[3])}</b>${ago(b[2])}`; tip.style.opacity = 1;
      tip.style.left = b[0] / W * r.width + "px"; tip.style.top = b[1] / (r.height / r.width * W) * r.height + "px";
    };
    hit.addEventListener("pointermove", move); hit.addEventListener("pointerdown", move);
    hit.addEventListener("pointerleave", () => { g.style.opacity = 0; tip.style.opacity = 0; });
  });
}
function bars(rows, key, fmtv, label) {
  if (!rows.length) return `<div class="empty">No runs recorded yet.</div>`;
  const W = 520, H = 170, B = 24, mx = Math.max(...rows.map(r => r[key])) || 1, bw = Math.min(56, (W - 20) / rows.length - 12);
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">${rows.map((r, i) => {
    const h = r[key] / mx * (H - B - 22), x = 10 + i * ((W - 20) / rows.length) + ((W - 20) / rows.length - bw) / 2;
    return `<path d="M${x},${H - B} v${-Math.max(h, 1)} q0,-4 4,-4 h${bw - 8} q4,0 4,4 v${Math.max(h, 1)} z" fill="#2456d6"/>
    <text x="${x + bw / 2}" y="${H - B - h - 8}" text-anchor="middle" font-size="11.5" fill="#121826" font-weight="600">${fmtv(r[key])}</text>
    <text x="${x + bw / 2}" y="${H - 6}" text-anchor="middle" font-size="11" fill="#6b7385">${esc(r.day.slice(5))}</text>`;
  }).join("")}</svg>`;
}

function tradeRows(trades) {
  if (!trades.length) return `<tr><td colspan="6" class="empty">No trades yet. A quiet day is allowed: the system only trades on a verified catalyst.</td></tr>`;
  return trades.map(t => {
    const st = t.status === "completed" ? "" : `<span class="chip open">${esc(t.status.replace("_", " "))}</span>`;
    return `<tr class="trade" tabindex="0" data-id="${t.id}"><td>${t.id}<td><b>${esc(t.symbol)}</b> ${st}<td>${t.entry_price ? usd(t.entry_price) : "–"}<td>${t.exit_price ? usd(t.exit_price) : "–"}
    <td>${t.pnl == null ? "–" : sgn(t.pnl, 2, "$") + ` <span class="muted">(${fmt(t.pnl_pct)}%)</span>`}<td><a href="${esc(safeUrl(t.news_url))}" target="_blank" rel="noopener">${esc(t.news_title)}</a></tr>
    <tr class="detail" id="d${t.id}" hidden><td><td colspan="5"><div class="why"><b>Catalyst score:</b> ${t.catalyst_score == null ? "–" : fmt(t.catalyst_score)} <span class="muted">(bar at entry ${t.min_score == null ? "–" : fmt(t.min_score)})</span><br><b>Liquidity:</b> ${esc(t.liquidity_note || "–")}<br><b>Why:</b> ${esc(t.reason)}<br><b>News published:</b> ${esc(t.news_published_at)} · <b>Source:</b> ${esc(t.source_id)}
    ${t.exit_reason ? `<br><b>Exit:</b> ${esc(t.exit_reason)}` : ""}<br><span class="muted">Broker orders: ${esc(t.entry_order_id)} / ${esc(t.exit_order_id || "–")}</span></div></tr>`;
  }).join("");
}
function wireRows() {
  document.querySelectorAll("tr.trade").forEach(r => {
    const go = () => { const d = $("#d" + r.dataset.id); d.hidden = !d.hidden; };
    r.addEventListener("click", e => { if (e.target.tagName !== "A") go(); });
    r.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
}
function trustBar(t) { return `<div class="trust"><div class="t"><i data-w="${(t * 100).toFixed(0)}"></i></div><b>${fmt(t)}</b></div>`; }

function karthik(d) {
  const s = d.stats, today = d.costs.at(-1), tot = d.costs.reduce((a, c) => a + c.total_usd, 0);
  return `<h1>Every trade, and why</h1><p class="sub">Karthik's full view. Window ${d.window[0]} to ${d.window[1]}. A completed trade means both the buy and the sell were filled at the broker.</p>
  <div class="grid kpis">
   ${kpi("Portfolio", `$${num(s.equity)}`, `started $100,000.00`)}
   ${kpi("Return", `<span class="${s.return_pct >= 0 ? "pos" : "neg"}">${s.return_pct >= 0 ? "▲" : "▼"} ${num(Math.abs(s.return_pct), 2, "", "%")}</span>`, `realised ${usd(s.realised_pnl)}`)}
   ${kpi("Completed trades", `${num(s.completed, 0)}<span class="muted" style="font-size:.55em"> / ${s.target}</span>`, `${s.open} open now`, `<div class="bar"><i data-w="${Math.min(100, s.completed / s.target * 100)}"></i></div>`)}
   ${kpi("Cost today", today ? usd(today.total_usd, 3) : "–", today ? `${today.runs} runs · ${today.api_calls} API calls` : "no runs yet")}
  </div>
  <div class="grid cols" style="margin-bottom:16px">
   <div class="card reveal" style="--i:4"><h2>Portfolio value</h2>${line(d.curve, "equity", "Portfolio value")}</div>
   <div class="card reveal" style="--i:5"><h2>Daily cost of running the system</h2>${bars(d.costs, "total_usd", v => usd(v, 3), "Daily running cost in US dollars")}
    <p class="note">Runner time at GitHub's list price ($0.008/min; free on a public repo), hosting $0, no AI model calls, from ${d.costs.reduce((a, c) => a + c.runs, 0)} recorded runs. Total so far ${usd(tot, 3)}.</p></div>
  </div>
  <div class="card reveal" style="--i:6;margin-bottom:16px"><h2>Trades <span class="muted" style="font-weight:450">· select a row for the full reason</span></h2>
   <div class="scroll"><table><thead><tr><th>#<th>Stock<th>Buy<th>Sell<th>Result<th>News behind it</thead><tbody>${tradeRows(d.trades)}</tbody></table></div></div>
  <div class="grid cols" style="margin-bottom:16px">
   <div class="card reveal" style="--i:7"><h2>News sources: followed, dropped, trusted</h2><div class="scroll"><table><thead><tr><th>Source<th>Status<th>Trust<th>Why</thead><tbody>
    ${d.sources.map(x => `<tr><td>${esc(x.name)}<td><span class="chip ${x.status === "followed" ? "on" : x.status === "dropped" ? "off" : ""}">${esc(x.status)}</span><td>${trustBar(x.trust)}<td class="muted">${esc(x.status_reason)}${x.trades_n ? ` · ${x.trades_n} closed` : ""}</tr>`).join("")}</tbody></table></div>
    <p class="note">Trust falls when a source's news leads to a losing trade, and a source whose trust falls too far is dropped.</p></div>
   <div class="card reveal" style="--i:8"><h2>Changes to the pilot's conditions</h2>
    ${d.directives.length ? d.directives.map(x => `<p style="margin:0 0 10px"><b>${esc(x.subject || "Email")}</b><br><span class="muted">${ago(x.at)} · from ${esc(x.from_addr)}</span><br><code>${esc(x.changes)}</code>${x.note !== "[]" ? `<br><span class="neg">Not understood: ${esc(x.note)}</span>` : ""}</p>`).join("") : `<div class="empty">None received yet.</div>`}
    <h2 style="margin-top:16px">Rules in force</h2><p class="note" style="margin:0">Max stock ${d.conditions.max_position_pct}% · hold up to ${d.conditions.max_hold_trading_days} trading days · cash floor ${d.conditions.cash_floor_pct}% · trading ${d.conditions.trading_enabled ? "on" : "paused"}</p></div>
  </div>
  <div class="card reveal" style="--i:9;margin-bottom:16px"><h2>Names excluded, and the exact rule that failed</h2><p class="note" style="margin-top:0">Liquidity rule: ${esc(d.liquidity_rule)}. Other rules: the article link must open logged out; the stock must be tradable and fractionable. Catalyst bar: ${fmt(d.conditions.min_signal_score)}.</p>
   ${d.excluded.length ? `<div class="scroll"><table><thead><tr><th>Stock<th>Score<th>Why excluded<th>News</thead><tbody>${d.excluded.map(x => `<tr><td><b>${esc(x.symbol)}</b><td>${fmt(x.score)}<td>${esc(x.exclusion)}<td><a href="${esc(safeUrl(x.url))}" target="_blank" rel="noopener">${esc(x.title)}</a></tr>`).join("")}</tbody></table></div>` : `<div class="empty">Nothing excluded yet.</div>`}</div>
  <div class="card reveal" style="--i:10"><h2>Evening reports sent</h2>${d.reports.length ? `<table><tbody>${d.reports.map(r => `<tr><td>${esc(r.day)}<td>${esc(r.subject)}<td>${ago(r.sent_at)}</tr>`).join("")}</tbody></table>` : `<div class="empty">None yet.</div>`}</div>`;
}
function family(d) {
  return `<h1>${esc(d.family)}</h1><p class="sub">This view shows this family's share only.</p>
  <div class="card reveal" style="margin-bottom:16px"><div class="kpi"><div class="l">Current value of your share</div></div><div class="big">$${num(d.value)}</div>
   <p class="sub" style="margin:8px 0 0">${sgn(d.gain, 2, "$")} · ${sgn(d.return_pct, 2, "")}% since the pilot began · started at ${usd(d.start_value)}</p></div>
  <div class="grid kpis">${kpi("Your share of the portfolio", num(d.share_pct, 4, "", "%"))}${kpi("Cash in your share", usd(d.cash))}${kpi("Trades finished", num(d.completed, 0), `${d.open} positions open`)}</div>
  <div class="card reveal" style="--i:3"><h2>Value of your share</h2>${line(d.curve, "value", "Value of your share")}</div>`;
}
function anand(d) {
  const s = d.stats;
  return `<h1>How the portfolio is doing</h1><p class="sub">A summary for Mr Anand.</p>
  <div class="card reveal" style="margin-bottom:16px"><div class="kpi"><div class="l">Portfolio value</div></div><div class="big">$${num(s.equity)}</div>
   <p class="sub" style="margin:8px 0 0">${sgn(s.equity - 100000, 2, "$")} · ${sgn(s.return_pct, 2, "")}% from $100,000.00</p></div>
  <div class="grid kpis">${kpi("Trades finished", `${num(s.completed, 0)}<span class="muted" style="font-size:.55em"> / ${s.target}</span>`, "needed before the committee can judge", `<div class="bar"><i data-w="${Math.min(100, s.completed / s.target * 100)}"></i></div>`)}
   ${kpi("Winning trades", s.win_rate == null ? "–" : num(s.win_rate, 0, "", "%"), "of finished trades")}${kpi("Open now", num(s.open, 0), "positions held")}</div>
  <div class="grid cols"><div class="card reveal" style="--i:4"><h2>Portfolio value</h2>${line(d.curve, "equity", "Portfolio value")}</div>
   <div class="card reveal" style="--i:5"><h2>Latest finished trades</h2>${d.recent.length ? `<table><tbody>${d.recent.map(t => `<tr><td><b>${esc(t.symbol)}</b><td>${sgn(t.pnl, 2, "$")}<td class="muted">${esc(t.exit_reason)}</tr>`).join("")}</tbody></table>` : `<div class="empty">None yet.</div>`}</div></div>`;
}
const VIEWS = {karthik, family, anand};
const NAMES = {karthik: "Karthik", family: "Family", anand: "Mr Anand"};

function chrome(inner, demo, gen) {
  const nav = Object.keys(VIEWS).map(k => `<a href="/${k}" ${k === view ? 'aria-current="page"' : ""}>${NAMES[k]}</a>`).join("");
  return `<div class="wrap"><header class="top"><div class="brand"><div class="mark"><svg viewBox="0 0 16 16" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round"><path d="M8 2v10M3 9c0 2.5 2.2 4 5 4s5-1.5 5-4M5.5 5h5"/></svg></div><div>Anchorline Capital<small>News-driven paper pilot · not investment advice</small></div></div>
  <nav class="seg" aria-label="Views">${nav}<span class="pill"></span></nav></header>${gen ? `<p class="muted asof">Data as of ${ago(gen)} · updated by the scheduled run, about every 15 minutes in market hours</p>` : ""}${demo ? `<div class="banner" role="status">DEMO DATA: invented rows for a local preview. Not the real pilot.</div>` : ""}${inner}</div>`;
}
function settle() {
  document.querySelectorAll(".cu").forEach(countUp);
  requestAnimationFrame(() => document.querySelectorAll("[data-w]").forEach(e => e.style.width = e.dataset.w + "%"));
  const cur = document.querySelector(".seg a[aria-current]"), pill = document.querySelector(".seg .pill");
  if (cur && pill) { pill.style.left = cur.offsetLeft + "px"; pill.style.width = cur.offsetWidth + "px"; }
  wireCharts(); wireRows();
}
// Each view reads only its own file (state.json = Karthik, state.family.json, state.anand.json) in the public repo, committed by the scheduled workflow.
// No keys, no server. raw.githubusercontent.com is fresh within minutes; jsDelivr is the fallback (it caches longer).
const CFG = window.ANCHORLINE || {};
const FILE = {karthik: "state.json", family: "state.family.json", anand: "state.anand.json"}[view] || "state.json";
function dataUrls() {
  const t = Date.now();
  const u = [];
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
async function load(first) {
  try {
    const all = await getState();
    const d = {...all[view], demo: all.demo, generated_at: all.generated_at};
    if (!first && document.querySelector("tr.detail:not([hidden])")) return;   // don't collapse what someone is reading
    document.title = `${NAMES[view] || "Dashboard"} · Anchorline Capital`;
    $("#app").innerHTML = chrome((VIEWS[view] || karthik)(d), d.demo, d.generated_at);
    settle();
  } catch (e) { $("#app").innerHTML = chrome(`<div class="card empty">Could not load data/state.json yet. Retrying.</div>`, false); }
}
load(true); setInterval(() => load(false), 120000);
