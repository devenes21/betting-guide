"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = p => (100 * p).toFixed(p < 0.1 ? 1 : 0) + "%";
const store = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set: (k, v) => localStorage.setItem(k, JSON.stringify(v)),
};
let D = null;            // index.json: όλες οι διοργανώσεις (ελαφριά μορφή)
const LG = {};            // πλήρη αρχεία ανά διοργάνωση, φορτώνονται όταν χρειαστούν
let lgFilter = store.get("lgFilter", "all");
let sport = store.get("sport", "all");       // all | football | basket
const isB = m => m.sport === "basket";
const sportOf = k => (D.leagues.find(l => l.key === k) || {}).sport === "basket" ? "basket" : "football";
let topWin = "auto";
let odds = store.get("odds", {});
let bets = store.get("bets", []);
let slip = store.get("slip", []);          // κουπόνι υπό κατασκευή (παρολί)
const MARGIN = 0.93;                        // εκτίμηση απόδοσης bookmaker = δίκαιη × 0.93
const estOdds = fair => Math.max(1.01, Math.round(fair * MARGIN * 100) / 100);
let settings = store.get("settings", { bankroll: 100, kelly: 0.25, minEv: 5 });
const view = $("#view");

const CATS = {
  "Όλα": () => true,
  "Γκολ": g => /1X2|Διπλή|DNB|Over\/Under γκολ|G\/G|Γκολ ομάδας|Καθαρή|Συνολικά|Μονά|Περιθώριο|χάντικαπ|Ακριβές/.test(g),
  "Ημίχρονα": g => /ημίχρον|Ημίχρον/.test(g),
  "Χρόνος": g => /λεπτό|τέλος|Πρώτο γκολ/.test(g),
  "Κόρνερ": g => g.startsWith("Κόρνερ"),
  "Κάρτες": g => g.startsWith("Κίτρινες"),
  "Σουτ": g => g.startsWith("Σουτ"),
  "Λοιπά": g => /^(Φάουλ|Οφσάιντ|Πάσες|Τάκλιν|Αποκρούσεις|Σέντρες)/.test(g),
};
const BCATS = {
  "Όλα": () => true,
  "Κύριες": g => /^(Νικητής|Τελικό|Χάντικαπ πόντων|Over\/Under πόντων|Πόντοι ομάδας|Περιθώριο)/.test(g),
  "Ημίχρονα": g => /ημίχρον|Ημίχρον/.test(g),
  "Δεκάλεπτα": g => /δεκάλεπτο/i.test(g),
  "Στατιστικά": g => /^(Ριμπάουντ|Ασίστ|Τρίποντα|Κλεψίματα|Κοψίματα|Λάθη|Φάουλ|Βολές|Επιθ)/.test(g),
  "Παίκτες": g => g.startsWith("Παίκτες"),
};
const catsOf = m => isB(m) ? BCATS : CATS;
const inCat = (m, c, g) => (catsOf(m)[c] || (() => false))(g);
const key = (m, s) => `${m.id}|${s.group}|${s.sel}`;
const evOf = (p, o) => p * o - 1;
const kellyOf = (p, o) => Math.max(0, (p * o - 1) / (o - 1));

function fmtDay(d) { return new Date(d).toLocaleDateString("el-GR", { weekday: "long", day: "numeric", month: "long" }); }
function fmtDayShort(d) { return new Date(d).toLocaleDateString("el-GR", { weekday: "short" }); }
function fmtTime(d) { return new Date(d).toLocaleTimeString("el-GR", { hour: "2-digit", minute: "2-digit", hour12: false }); }
function short(n) {
  return n.replace("Manchester ", "Man ").replace("Nottingham Forest", "Nott'm Forest").replace("Brighton & Hove Albion", "Brighton")
    .replace("Wolverhampton Wanderers", "Wolves").replace("Tottenham Hotspur", "Tottenham").replace("AFC ", "").replace(" United", " Utd");
}
function m1x2(m) { return m.p || m.markets.filter(s => s.group.startsWith("Τελικό")).map(s => s.p); }
const LNAME = k => D.leagues.find(l => l.key === k) || { name: k, flag: "" };
async function loadLeague(k) {
  if (!LG[k]) LG[k] = await fetch(`data/${k}.json`, { cache: "no-cache" }).then(r => r.json());
  return LG[k];
}
async function allFull() {
  const ls = await Promise.all(D.leagues.map(l => loadLeague(l.key)));
  return ls.flatMap(l => l.matches);
}
function loading() { view.innerHTML = `<p class="muted center pad">Φόρτωση…</p>`; }
const dayKey = d => new Date(d).toLocaleDateString("sv-SE");   // YYYY-MM-DD τοπικά
function leagueChips(cur, attr, withAll = true) {
  const ls = D.leagues.filter(l => sport === "all" || sportOf(l.key) === sport);
  const items = (withAll ? [{ key: "all", name: "Όλες", flag: "" }] : []).concat(ls);
  return `<div class="lchips">${items.map(l => `<button class="lchip ${cur === l.key ? "on" : ""}" ${attr}="${l.key}">${l.flag} ${esc(l.name)}${l.n != null ? ` <span>${l.n}</span>` : ""}</button>`).join("")}</div>`;
}

function sportChips() {
  return `<div class="seg sp">${[["all", "Όλα"], ["football", "⚽ Ποδόσφαιρο"], ["basket", "🏀 Μπάσκετ"]].map(([k, l]) => `<button data-sp="${k}" class="${sport === k ? "on" : ""}">${l}</button>`).join("")}</div>`;
}
function bindSport(rerender) {
  view.querySelectorAll("[data-sp]").forEach(b => b.onclick = () => {
    sport = b.dataset.sp; store.set("sport", sport);
    if (lgFilter !== "all" && sport !== "all" && sportOf(lgFilter) !== sport) { lgFilter = "all"; store.set("lgFilter", lgFilter); }
    rerender();
  });
}
const sportOk = m => sport === "all" || (isB(m) ? "basket" : "football") === sport;
function setTop(title, back) {
  $("#title").textContent = title;
  $("#back").hidden = !back;
  document.querySelectorAll(".tabs button").forEach(b => b.classList.toggle("on", location.hash.slice(1).split("/")[0] === b.dataset.nav || (b.dataset.nav === "matches" && (location.hash.startsWith("#m/") || !location.hash.slice(1)))));
}

// ------------------------------------------------------------------ τοπ της ημέρας
function rankPicks(sel) {
  const out = [];
  for (const m of D.matches.filter(m => sportOk(m) && sel(m))) {
    if ((m.data_n || 0) < 10) continue;   // όχι αγώνες με λίγα δεδομένα στο ταμπλό
    const rel = Math.min(1, m.data_n / 15);
    const best = (m.picks || []).filter(p => p.tier !== "risk" && p.p_eff >= 0.55)
      .map(p => ({ ...p, rank: p.score * rel })).sort((a, b) => b.rank - a.rank)[0];
    if (best) out.push({ m, p: best });
  }
  return out.sort((a, b) => b.p.rank - a.p.rank).slice(0, 6);
}
function topPicks(win) {
  const today = dayKey(new Date());
  if (win === "auto") {   // η πρώτη μέρα (από σήμερα) που έχει αξιόπιστες προτάσεις
    const days = [...new Set(D.matches.map(m => dayKey(m.date)))].filter(d => d >= today).sort();
    for (const d of days) {
      const list = rankPicks(m => dayKey(m.date) === d);
      if (list.length) return { list, label: d === today ? "Σήμερα" : `Επόμενη αγωνιστική μέρα: ${fmtDay(d + "T12:00")}` };
    }
    return { list: [], label: "" };
  }
  const n = { today: 0, tomorrow: 1, d3: 2, week: 6 }[win];
  const lo = win === "tomorrow" ? 1 : 0;
  const t0 = new Date(today + "T00:00");
  const lim = k => dayKey(new Date(t0.getTime() + k * 864e5));
  return { list: rankPicks(m => dayKey(m.date) >= lim(lo) && dayKey(m.date) <= lim(n)), label: "" };
}
function topBoard() {
  const { list, label } = topPicks(topWin);
  const wins = [["auto", "Επόμενη μέρα"], ["today", "Σήμερα"], ["tomorrow", "Αύριο"], ["d3", "3 μέρες"], ["week", "Εβδομάδα"]];
  return `<div class="top-board"><div class="tb-h">Τοπ επιλογές της μέρας 🍭</div>
    <div class="tb-w">${wins.map(([k, l]) => `<button data-tw="${k}" class="${topWin === k ? "on" : ""}">${l}</button>`).join("")}</div>
    ${label ? `<div class="small muted" style="margin:2px 0 6px">${label}</div>` : ""}
    ${list.length ? list.map(({ m, p }, i) => `<div class="tb-row" data-id="${m.id}">
      <div class="tb-n">${i + 1}</div>
      <div class="tb-b"><div class="small muted">${LNAME(m.league).flag} ${fmtDayShort(m.date)} ${fmtTime(m.date)} · ${esc(short(m.home))} – ${esc(short(m.away))}</div>
        <div class="tb-sel">${esc(p.sel)} <span class="small muted">· ${esc(p.tier === "stat" ? p.title : p.group)}</span></div>
        <div class="small muted">${esc(p.why)}</div></div>
      <div class="tb-r"><b>${pct(p.p_eff)}</b><div class="small muted">από</div><b class="acc">${minOdds(p.fair)}</b></div></div>`).join("")
      : `<div class="muted small pad center">Δεν υπάρχουν αγώνες σε αυτό το διάστημα.</div>`}
    <div class="small muted" style="margin-top:6px">Η κατάταξη βγαίνει από το πόσο ξεχωρίζει κάθε αγώνας από έναν μέσο αγώνα και πόσο σίγουρο είναι. «από» = ελάχιστη απόδοση για να αξίζει.</div></div>`;
}

// ------------------------------------------------------------------ λίστα αγώνων
function renderMatches() {
  setTop("Στοιχηματικός Οδηγός");
  let html = sportChips() + topBoard() + leagueChips(lgFilter, "data-lg"), day = "";
  const list = D.matches.filter(m => sportOk(m) && (lgFilter === "all" || m.league === lgFilter));
  for (const m of list) {
    const d = fmtDay(m.date);
    if (d !== day) { html += `<div class="day">${d}</div>`; day = d; }
    const nOdds = Object.keys(odds).filter(k => k.startsWith(m.id + "|")).length;
    if (isB(m)) { html += basketCard(m, nOdds); continue; }
    const [p1, px, p2] = m.p;
    html += `<div class="card match" data-id="${m.id}">
      <div class="mrow"><div class="time">${fmtTime(m.date)}<br><span class="small">${LNAME(m.league).flag}</span></div>
        <div class="teams"><div>${esc(m.home)}</div><div>${esc(m.away)}</div></div>
        <div class="xg">xG<br><b>${m.xg[0].toFixed(2)}</b><br><b>${m.xg[1].toFixed(2)}</b></div></div>
      <div class="bar"><div class="b1" style="flex:${p1}">${pct(p1)}</div><div class="bx" style="flex:${px}">${pct(px)}</div><div class="b2" style="flex:${p2}">${pct(p2)}</div></div>
      ${mainPick(m)}
      <div class="chips"><span class="chip">Πιθ. σκορ <b>${m.likely_score}</b></span>
        <span class="chip">O2.5 <b>${pct(m.o25)}</b></span><span class="chip">G/G <b>${pct(m.btts)}</b></span>
        <span class="chip">Κόρνερ <b>${m.corners}</b></span><span class="chip">Κάρτες <b>${m.cards}</b></span>
        ${m.inj ? `<span class="chip">🚑 <b>${m.inj}</b></span>` : ""}${nOdds ? `<span class="chip">✏️ <b>${nOdds}</b></span>` : ""}
        ${m.data_n < 10 ? `<span class="chip" title="λίγα δεδομένα">⚠️ λίγα δεδομένα</span>` : ""}</div></div>`;
  }
  if (!list.length) html += `<p class="muted center pad">Δεν υπάρχουν προγραμματισμένοι αγώνες τις επόμενες μέρες σε αυτή τη διοργάνωση.</p>`;
  view.innerHTML = html;
  view.querySelectorAll(".match, .tb-row").forEach(c => c.onclick = () => location.hash = `m/${c.dataset.id}/picks`);
  view.querySelectorAll("[data-lg]").forEach(b => b.onclick = () => { lgFilter = b.dataset.lg; store.set("lgFilter", lgFilter); renderMatches(); });
  view.querySelectorAll("[data-tw]").forEach(b => b.onclick = () => { topWin = b.dataset.tw; renderMatches(); });
  bindSport(renderMatches);
}
function basketCard(m, nOdds) {
  const [p1, p2] = m.p;
  const fav = m.spread >= 0 ? m.home : m.away;
  return `<div class="card match" data-id="${m.id}">
    <div class="mrow"><div class="time">${fmtTime(m.date)}<br><span class="small">${LNAME(m.league).flag}</span></div>
      <div class="teams"><div>${esc(m.home)}</div><div>${esc(m.away)}</div></div>
      <div class="xg">Πόντοι<br><b>${m.pts[0].toFixed(0)}</b><br><b>${m.pts[1].toFixed(0)}</b></div></div>
    <div class="bar"><div class="b1" style="flex:${p1}">${pct(p1)}</div><div class="b2" style="flex:${p2}">${pct(p2)}</div></div>
    ${mainPick(m)}
    <div class="chips"><span class="chip">Πιθ. σκορ <b>${m.likely_score}</b></span>
      <span class="chip">Σύνολο <b>${m.total.toFixed(1)}</b></span><span class="chip">${esc(short(fav))} <b>−${Math.abs(m.spread).toFixed(1)}</b></span>
      ${nOdds ? `<span class="chip">✏️ <b>${nOdds}</b></span>` : ""}
      ${m.data_n < 10 ? `<span class="chip">⚠️ λίγα δεδομένα</span>` : ""}</div></div>`;
}

// ------------------------------------------------------------------ αγώνας
async function renderMatch(id, tab) {
  const lite = D.matches.find(x => x.id === id);
  if (!lite) return (location.hash = "matches");
  if (!LG[lite.league]) { loading(); await loadLeague(lite.league); }
  const m = LG[lite.league].matches.find(x => x.id === id);
  setTop(`${short(m.home)} – ${short(m.away)}`, true);
  const B = isB(m);
  const [p1, px, p2] = B ? [lite.p[0], 0, lite.p[1]] : m1x2(m);
  let html = `<div class="card hero"><div class="small muted">${LNAME(m.league).flag} ${esc(LNAME(m.league).name)} · ${fmtDay(m.date)} · ${fmtTime(m.date)}${m.venue ? " · " + esc(m.venue) : ""}</div>
    <div class="vs" style="margin-top:8px"><div class="tn">${esc(m.home)}</div><div class="sc">${m.likely_score}</div><div class="tn">${esc(m.away)}</div></div>
    <div class="bar"><div class="b1" style="flex:${p1}">1 ${pct(p1)}</div>${B ? "" : `<div class="bx" style="flex:${px}">X ${pct(px)}</div>`}<div class="b2" style="flex:${p2}">2 ${pct(p2)}</div></div>
    ${B ? `<div class="small muted center" style="margin-top:6px">Νίκη με την παράταση · σύνολο ${lite.total.toFixed(1)} · χάντικαπ ${esc(short(lite.spread >= 0 ? m.home : m.away))} −${Math.abs(lite.spread).toFixed(1)}</div>` : ""}
    ${m.data_n < 10 ? `<div class="small" style="margin-top:8px;color:var(--warn)">⚠️ Λίγα δεδομένα για μία από τις ομάδες (${m.data_n} αγώνες) – οι προβλέψεις είναι λιγότερο αξιόπιστες.</div>` : ""}
    ${m.referee ? `<div class="small muted" style="margin-top:8px">Διαιτητής: ${esc(m.referee)}${m.referee_info ? ` (${m.referee_info.yellow_avg.toFixed(1)} κίτρινες/αγώνα σε ${m.referee_info.n})` : ""}</div>` : ""}</div>
    <div class="seg">${[["picks", "Τι να παίξω"], ["markets", "Αγορές"], ["analysis", "Ανάλυση"], ["squad", B ? "Παίκτες" : "Απουσίες"]].map(([k, l]) => `<button data-t="${k}" class="${tab === k ? "on" : ""}">${l}</button>`).join("")}</div>
    <div id="tabc"></div>`;
  view.innerHTML = html;
  view.querySelectorAll(".seg button").forEach(b => b.onclick = () => history.replaceState(null, "", `#m/${id}/${b.dataset.t}`) || renderMatch(id, b.dataset.t));
  const c = $("#tabc");
  if (tab === "picks") renderPicks(m, c);
  else if (tab === "markets") renderMarkets(m, c);
  else if (tab === "analysis") (B ? renderBAnalysis : renderAnalysis)(m, c);
  else (B ? renderPlayers : renderSquad)(m, c);
}

let cat = "Όλα", q = "";
function renderMarkets(m, c) {
  if (!catsOf(m)[cat]) cat = "Όλα";
  c.innerHTML = `<input class="search" placeholder="${isB(m) ? "Αναζήτηση (π.χ. over, ριμπάουντ, όνομα παίκτη)" : "Αναζήτηση αγοράς (π.χ. κόρνερ, over, 30')"}" value="${esc(q)}">
    <div class="chips" style="margin:0 0 10px">${Object.keys(catsOf(m)).map(k => `<button class="chip" data-c="${k}" style="${k === cat ? "border-color:var(--acc);color:var(--txt)" : ""}">${k}</button>`).join("")}</div>
    <p class="note small">Γράψε την απόδοση του bookmaker δίπλα σε όποια επιλογή θες. Το πράσινο σημαίνει ότι η απόδοση είναι μεγαλύτερη από τη «δίκαιη» του μοντέλου κατά ≥${settings.minEv}% (θετική αναμενόμενη αξία).</p>
    <div id="groups"></div>`;
  const inp = $(".search", c);
  inp.oninput = () => { q = inp.value; drawGroups(m); };
  c.querySelectorAll("[data-c]").forEach(b => b.onclick = () => { cat = b.dataset.c; renderMarkets(m, c); });
  drawGroups(m);
}

function drawGroups(m) {
  const box = $("#groups");
  const groups = {};
  const ql = q.trim().toLowerCase();
  for (const s of m.markets) {
    if (!inCat(m, cat, s.group)) continue;
    if (ql && !(s.group + " " + s.sel).toLowerCase().includes(ql)) continue;
    (groups[s.group] = groups[s.group] || []).push(s);
  }
  const names = Object.keys(groups);
  box.innerHTML = names.map((g, gi) => `<details class="grp" ${gi < 4 || ql ? "open" : ""}><summary>${esc(g)}</summary>
    <div class="hdr"><span></span><span>Πιθαν.</span><span>Δίκαιη</span><span>Απόδοση</span><span></span></div>
    ${groups[g].map(s => selRow(m, s)).join("")}</details>`).join("") || `<p class="muted center pad">Καμία αγορά.</p>`;
  box.querySelectorAll("input[data-k]").forEach(i => {
    i.oninput = () => {
      const v = parseFloat(i.value.replace(",", "."));
      if (v > 1) odds[i.dataset.k] = v; else delete odds[i.dataset.k];
      store.set("odds", odds);
      const row = i.closest(".sel");
      const s = m.markets.find(x => key(m, x) === i.dataset.k);
      const { cls, ev } = evParts(m, s);
      row.className = "sel " + cls;
      row.querySelector(".ev")?.remove();
      if (ev) row.insertAdjacentHTML("beforeend", ev);
      const b = row.querySelector("[data-bet]");
      if (b) b.onclick = () => addBet(m, s);
    };
  });
  box.querySelectorAll("[data-bet]").forEach(b => b.onclick = () => addBet(m, m.markets.find(x => key(m, x) === b.dataset.bet)));
  box.querySelectorAll("[data-add]").forEach(b => b.onclick = () => { toggleSlip(m, m.markets.find(x => key(m, x) === b.dataset.add)); b.classList.toggle("on", inSlip(b.dataset.add)); b.textContent = inSlip(b.dataset.add) ? "✓" : "+"; });
}

function evParts(m, s) {
  const k = key(m, s), o = odds[k];
  if (!o) return { cls: "", ev: "" };
  const e = evOf(s.p, o), kl = kellyOf(s.p, o) * settings.kelly;
  return {
    cls: e * 100 >= settings.minEv ? "val" : e < 0 ? "neg" : "",
    ev: `<div class="ev"><span class="${e >= 0 ? "pos" : "ng"}">EV ${(e * 100).toFixed(1)}%</span>
      ${e > 0 ? `<span class="muted">Ποντάρισμα (Kelly×${settings.kelly}): ${(kl * 100).toFixed(1)}% = ${(kl * settings.bankroll).toFixed(2)}€</span>` : ""}
      <button class="btn" data-bet="${esc(k)}">+ Στοίχημα</button></div>`,
  };
}
function selRow(m, s) {
  const k = key(m, s), o = odds[k];
  const { cls, ev } = evParts(m, s);
  return `<div class="sel ${cls}"><div class="nm">${esc(s.sel)}${s.note ? `<small>${esc(s.note)}</small>` : ""}</div>
    <div class="pr">${pct(s.p)}</div><div class="fo">${s.fair.toFixed(2)}</div>
    <input inputmode="decimal" placeholder="—" data-k="${esc(k)}" value="${o ?? ""}"><button class="addc ${inSlip(k) ? "on" : ""}" data-add="${esc(k)}" aria-label="Στο κουπόνι">${inSlip(k) ? "✓" : "+"}</button>${ev}</div>`;
}

function cmpRow(label, a, b, digits = 2) {
  const t = (a + b) || 1;
  return `<div class="cmp"><div class="l">${a.toFixed(digits)}</div><div class="mid"><small>${esc(label)}</small>
    <div class="twin"><div class="a" style="flex:${a / t}"></div><div class="b" style="flex:${b / t}"></div></div></div><div class="r">${b.toFixed(digits)}</div></div>`;
}

function renderAnalysis(m, c) {
  const H = m.home, A = m.away;
  let h = `<h3>Αναμενόμενα (μοντέλο)</h3><div class="card"><div class="cmp small muted"><div class="l">${esc(short(H))}</div><div></div><div class="r">${esc(short(A))}</div></div>`;
  for (const [k, [a, b]] of Object.entries(m.expected)) h += cmpRow(k, a, b, a > 50 ? 0 : (k === "Γκολ" ? 2 : 1));
  h += `</div><h3>Δύναμη ομάδων</h3><div class="card note">Επίθεση: πόσα γκολ/xG δημιουργεί σε σχέση με τον μέσο όρο (1.00). Άμυνα: πόσα επιτρέπει (<1 = καλύτερη).<br><br>
    <b>${esc(H)}</b>: επίθεση ${m.ratings[H].att} · άμυνα ${m.ratings[H].def}<br><b>${esc(A)}</b>: επίθεση ${m.ratings[A].att} · άμυνα ${m.ratings[A].def}</div>`;
  const ah = m.averages[H], aa = m.averages[A];
  const f = v => v == null ? "–" : (v > 50 ? Math.round(v) : v.toFixed(1));
  const avgTable = (title, x, y, nx, ny) => `<h3>${title}</h3><div class="card"><table><tr><th>Ανά αγώνα</th><th></th><th>${esc(short(H))}<br><small>υπέρ / κατά</small></th><th>${esc(short(A))}<br><small>υπέρ / κατά</small></th></tr>
    ${Object.keys(x.stats).map(k => `<tr><td>${k}</td><td></td><td>${f(x.stats[k][0])} / ${f(x.stats[k][1])}</td><td>${f(y.stats[k][0])} / ${f(y.stats[k][1])}</td></tr>`).join("")}
    <tr><td colspan="4" class="small muted" style="text-align:left">Αγώνες: ${nx} · ${ny}</td></tr></table></div>`;
  h += avgTable(`${esc(short(H))} εντός · ${esc(short(A))} εκτός`, ah.home, aa.away, ah.home.n, aa.away.n);
  h += avgTable("Σύνολο σεζόν", ah.all, aa.all, ah.all.n, aa.all.n);
  h += `<h3>Συχνότητες σεζόν</h3><div class="card"><table><tr><th>Αγορά</th><th></th><th>${esc(short(H))}</th><th>${esc(short(A))}</th></tr>
    ${Object.keys(ah.rates).map(k => `<tr><td>${k}</td><td></td><td>${ah.rates[k]}%</td><td>${aa.rates[k]}%</td></tr>`).join("")}</table></div>`;
  h += `<h3>Μεταξύ τους (τελευταίοι αγώνες)</h3><div class="card">${m.h2h.length ? `<table><tr><th>Ημ/νία</th><th>Αγώνας</th><th>Σκορ</th><th>Ημ.</th><th>Κόρ.</th><th>Κάρ.</th></tr>
    ${m.h2h.map(x => `<tr><td>${x.date.slice(2)}</td><td>${esc(short(x.home))} – ${esc(short(x.away))}</td><td><b>${x.score}</b></td><td>${x.ht ?? "–"}</td><td>${x.corners ?? "–"}</td><td>${x.cards ?? "–"}</td></tr>`).join("")}</table>` : `<span class="muted">Δεν υπάρχουν πρόσφατοι αγώνες στην κατηγορία.</span>`}</div>`;
  c.innerHTML = h;
}

const STATUS = { i: ["Τραυματίας", "t-i"], d: ["Αμφίβολος", "t-d"], s: ["Τιμωρία", "t-s"], n: ["Μη διαθέσιμος", "t-n"] };
function renderSquad(m, c) {
  let h = "";
  for (const t of [m.home, m.away]) {
    const inj = m.injuries[t];
    h += `<h3>${esc(t)}</h3><div class="card"><div class="mrow" style="justify-content:space-between"><span class="small muted">Φόρμα (νεότερο αριστερά)</span>
      <div class="form">${m.form[t].map(x => `<div class="f f${{ "Ν": "W", "Ι": "D", "Η": "L" }[x.res]}" title="${esc(x.opp)}">${x.res}</div>`).join("")}</div></div>
      <table style="margin-top:8px"><tr><th>Ημ/νία</th><th>Αντίπαλος</th><th>Σκορ</th><th>xG</th></tr>
      ${m.form[t].map(x => `<tr><td>${x.date.slice(5)}</td><td>${x.ha} ${esc(short(x.opp))} <span class="muted small">${x.comp || ""}</span></td><td><b>${x.score}</b></td><td>${x.xg == null ? "–" : `${x.xg}-${x.xga}${x.xg_real ? "" : "*"}`}</td></tr>`).join("")}</table>
      <p class="small muted">* εκτίμηση xG από σουτ (δεν υπήρχε επίσημο xG)</p></div>
      ${!inj.available ? `<div class="card note small">Δεν υπάρχουν δωρεάν δεδομένα τραυματισμών για αυτή την ομάδα (μόνο για ομάδες Premier League). Έλεγξε τις απουσίες πριν παίξεις.</div>` : ""}
      <div class="card" ${!inj.available ? "hidden" : ""}><div class="small muted" style="margin-bottom:6px">Απουσίες · επίδραση στην επίθεση: <b style="color:var(--txt)">−${(100 * (1 - inj.att_mult)).toFixed(1)}%</b>, στην άμυνα: <b style="color:var(--txt)">+${(100 * (inj.def_mult - 1)).toFixed(1)}%</b> γκολ κατά</div>
      ${inj.list.length ? inj.list.map(p => `<div class="inj"><div><b>${esc(p.name)}</b> <span class="muted small">${p.pos} · ${p.starts} βασικός · ${p.goals}γκ ${p.assists}ασ</span><br><span class="small muted">${esc(p.news)}</span></div>
        <div style="text-align:right;white-space:nowrap"><span class="tag ${STATUS[p.status]?.[1] || "t-n"}">${STATUS[p.status]?.[0] || p.status}</span>${p.chance != null ? `<br><span class="small muted">${p.chance}% να παίξει</span>` : ""}</div></div>`).join("") : `<span class="muted">Καμία γνωστή απουσία.</span>`}</div>`;
  }
  c.innerHTML = h;
}

// ------------------------------------------------------------------ τι να παίξω
const TIER = { safe: ["🍬", "#2bc59a"], main: ["🍭", "#ffc93c"], risk: ["🔥", "#ff2e88"], stat: ["📐", "#9a7bff"] };
const minOdds = fair => (fair * (1 + settings.minEv / 100)).toFixed(2);
function mainPick(m) {
  const arr = Array.isArray(m.picks) ? m.picks : m.picks?.picks || [];
  const p = arr.find(x => x.tier === "main") || arr[0];
  return p ? `<div class="tip">👉 <b>${esc(p.sel)}</b> <span class="muted">· ${pct(p.p_eff)} · παίξ' το από <b>${minOdds(p.fair)}</b></span></div>` : "";
}
function verdict(p, o) {
  if (!o) return `<span class="muted">Γράψε την απόδοση που βρήκες για να σου πω αν αξίζει.</span>`;
  const e = evOf(1 / p.fair, o);
  if (e * 100 >= settings.minEv) return `<span class="pos">✅ Αξίζει – EV +${(e * 100).toFixed(1)}%</span>`;
  if (e >= 0) return `<span class="muted">➖ Οριακή – EV +${(e * 100).toFixed(1)}% (θέλει ≥ ${minOdds(p.fair)})</span>`;
  return `<span class="ng">❌ Χαμηλή απόδοση – EV ${(e * 100).toFixed(1)}% (θέλει ≥ ${minOdds(p.fair)})</span>`;
}
function renderPicks(m, c) {
  const P = m.picks;
  if (!P) { c.innerHTML = `<p class="muted center pad">Δεν υπάρχουν προτάσεις.</p>`; return; }
  const g = m.expected["Γκολ"];
  let h = isB(m) ? `<div class="card note">Αναμενόμενοι πόντοι: <b style="color:var(--txt)">${esc(short(m.home))} ${m.expected["Πόντοι"][0].toFixed(1)} – ${m.expected["Πόντοι"][1].toFixed(1)} ${esc(short(m.away))}</b>
    <div class="small" style="margin-top:8px">Στο μπάσκετ η διαφορά κυμαίνεται πολύ (±12 πόντοι συνήθως). Οι προτάσεις παίζουν με χάντικαπ και σύνολα, όχι με το ακριβές σκορ.</div></div>` : `<div class="card note">Αναμενόμενα γκολ: <b style="color:var(--txt)">${esc(short(m.home))} ${g[0].toFixed(2)} – ${g[1].toFixed(2)} ${esc(short(m.away))}</b><br>
    Πιθανότερα σκορ: ${(P.top_scores || []).map(t => `<span class="chip"><b>${t.score}</b> ${pct(t.p)}</span>`).join(" ")}
    <div class="small" style="margin-top:8px">Ακόμα και το πιθανότερο σκορ βγαίνει σπάνια (~10%). Γι' αυτό οι προτάσεις καλύπτουν <b>ομάδες σκορ</b>, όχι ένα σκορ.</div></div>`;
  for (const p of P.picks) {
    const k = key(m, p), o = odds[k];
    h += `<div class="card pick" style="border-left:4px solid ${TIER[p.tier][1]}">
      <div class="small muted">${TIER[p.tier][0]} ${esc(p.title)}</div>
      <div class="mrow" style="justify-content:space-between;margin-top:4px"><div style="min-width:0"><div class="psel">${esc(p.sel)}</div><div class="small muted">${esc(p.group)}</div></div>
        <div style="text-align:right;white-space:nowrap"><div class="pp">${pct(p.p_eff)}</div><div class="small muted">δίκαιη ${p.fair.toFixed(2)}</div></div></div>
      <div class="why">${esc(p.why)}.${p.base != null ? ` Σε έναν μέσο αγώνα θα ήταν ${pct(p.base)}.` : ""}</div>
      ${p.covers?.length ? `<div class="small" style="margin-top:6px">Κερδίζει με: ${p.covers.map(x => `<span class="chip">${x}</span>`).join(" ")}</div>` : ""}
      ${p.alt ? `<div class="small muted" style="margin-top:6px">Εναλλακτικά <b style="color:var(--txt)">${esc(p.alt.group)} ${esc(p.alt.sel)}</b>: ${pct(p.alt.p)}, δίκαιη ${p.alt.fair.toFixed(2)}${p.alt.note ? " (" + esc(p.alt.note) + ")" : ""} – παίξ' το από ${minOdds(p.alt.fair)}</div>` : ""}
      <div class="pbox"><div>Παίξ' το από απόδοση <b>${minOdds(p.fair)}</b> και πάνω</div>
        <input inputmode="decimal" placeholder="απόδοση" data-pk="${esc(k)}" value="${o ?? ""}"></div>
      <div class="pv" data-pv="${esc(k)}">${verdict(p, o)}</div>
      <div class="row" style="margin-top:10px"><button class="btn ghost" data-addp="${esc(k)}">${inSlip(k) ? "✓ Στο κουπόνι" : "+ Στο κουπόνι"}</button>
      ${o && evOf(1 / p.fair, o) > 0 ? `<button class="btn" data-bet="${esc(k)}">+ Στοίχημα</button>` : ""}</div></div>`;
  }
  h += `<p class="note small">🍬 Ασφαλής: μεγάλη πιθανότητα, μικρή απόδοση · 🍭 Βασική: η πιο ισορροπημένη · 🔥 Μεγαλύτερη απόδοση: πιο ρισκαδόρικη · 📐 Στατιστικά.<br>
    Η εφαρμογή διαλέγει όπου <b>αυτός ο αγώνας ξεχωρίζει από έναν μέσο αγώνα</b>. Η «δίκαιη» απόδοση είναι η τιμή όπου δεν κερδίζεις ούτε χάνεις μακροπρόθεσμα· παίζεις μόνο αν ο bookmaker δίνει περισσότερα.</p>`;
  c.innerHTML = h;
  c.querySelectorAll("input[data-pk]").forEach(i => i.onchange = () => {
    const v = parseFloat(i.value.replace(",", "."));
    if (v > 1) odds[i.dataset.pk] = v; else delete odds[i.dataset.pk];
    store.set("odds", odds);
    renderPicks(m, c);
  });
  c.querySelectorAll("[data-bet]").forEach(b => b.onclick = () => addBet(m, m.markets.find(x => key(m, x) === b.dataset.bet) || P.picks.find(x => key(m, x) === b.dataset.bet)));
  c.querySelectorAll("[data-addp]").forEach(b => b.onclick = () => { const pk = P.picks.find(x => key(m, x) === b.dataset.addp); toggleSlip(m, { ...pk, p: pk.p_eff ?? pk.p }); renderPicks(m, c); });
}

// ------------------------------------------------------------------ μπάσκετ: ανάλυση / παίκτες
function renderBAnalysis(m, c) {
  const H = m.home, A = m.away;
  let h = `<h3>Αναμενόμενα (μοντέλο)</h3><div class="card"><div class="cmp small muted"><div class="l">${esc(short(H))}</div><div></div><div class="r">${esc(short(A))}</div></div>`;
  for (const [k, [a, b]] of Object.entries(m.expected)) h += cmpRow(k, a, b, 1);
  const r = m.ratings;
  h += `</div><h3>Δύναμη ομάδων</h3><div class="card note">Πόντοι ανά 100 κατοχές. Επίθεση: πόσους βάζει (μεγαλύτερο = καλύτερο). Άμυνα: πόσους δέχεται (μικρότερο = καλύτερο).<br><br>
    <b>${esc(H)}</b>: επίθεση ${r[H].off ?? "–"} · άμυνα ${r[H].def ?? "–"}<br><b>${esc(A)}</b>: επίθεση ${r[A].off ?? "–"} · άμυνα ${r[A].def ?? "–"}</div>`;
  const ah = m.averages[H], aa = m.averages[A];
  const f = v => v == null ? "–" : v.toFixed(1);
  const avgTable = (title, x, y) => `<h3>${title}</h3><div class="card"><table><tr><th>Ανά αγώνα</th><th></th><th>${esc(short(H))}<br><small>υπέρ / κατά</small></th><th>${esc(short(A))}<br><small>υπέρ / κατά</small></th></tr>
    ${Object.keys(x.stats).map(k => `<tr><td>${k}</td><td></td><td>${f(x.stats[k][0])} / ${f(x.stats[k][1])}</td><td>${f(y.stats[k]?.[0])} / ${f(y.stats[k]?.[1])}</td></tr>`).join("")}
    <tr><td colspan="4" class="small muted" style="text-align:left">Αγώνες: ${x.n} (${x.w} νίκες) · ${y.n} (${y.w} νίκες)</td></tr></table></div>`;
  h += avgTable(`${esc(short(H))} εντός · ${esc(short(A))} εκτός`, ah.home, aa.away);
  h += avgTable("Σύνολο σεζόν", ah.all, aa.all);
  h += `<h3>Μεταξύ τους (τελευταίοι αγώνες)</h3><div class="card">${m.h2h.length ? `<table><tr><th>Ημ/νία</th><th>Αγώνας</th><th>Σκορ</th><th>Σύνολο</th></tr>
    ${m.h2h.map(x => `<tr><td>${x.date.slice(2)}</td><td>${esc(short(x.home))} – ${esc(short(x.away))}</td><td><b>${x.score}</b></td><td>${x.total}</td></tr>`).join("")}</table>` : `<span class="muted">Δεν υπάρχουν πρόσφατοι αγώνες μεταξύ τους.</span>`}</div>`;
  c.innerHTML = h;
}
function renderPlayers(m, c) {
  let h = `<div class="card note small">Προβολή για αυτόν τον αγώνα: λεπτά × απόδοση ανά λεπτό στους τελευταίους 12 αγώνες (οι πιο πρόσφατοι μετράνε περισσότερο), προσαρμοσμένη στον αντίπαλο. Σε παρένθεση ο μέσος όρος του. ⛔ = δεν έπαιξε στους 2 τελευταίους (πιθανή απουσία). Δεν υπάρχουν δωρεάν επίσημα δεδομένα τραυματισμών για το μπάσκετ, γι' αυτό έλεγξε τις απουσίες πριν παίξεις.</div>`;
  for (const t of [m.home, m.away]) {
    const fm = m.form[t] || [];
    h += `<h3>${esc(t)}</h3><div class="card"><div class="mrow" style="justify-content:space-between"><span class="small muted">Φόρμα (νεότερο αριστερά)</span>
      <div class="form">${fm.map(x => `<div class="f f${x.res === "Ν" ? "W" : "L"}" title="${esc(x.opp)} ${x.score}">${x.res}</div>`).join("")}</div></div>
      <table style="margin-top:8px"><tr><th>Ημ/νία</th><th>Αντίπαλος</th><th>Σκορ</th><th>Σύν.</th></tr>
      ${fm.map(x => `<tr><td>${x.date.slice(5)}</td><td>${x.ha} ${esc(short(x.opp || ""))}</td><td><b>${x.score}</b></td><td>${x.total}</td></tr>`).join("")}</table></div>
      <div class="card scroll"><table class="pl"><tr><th>Παίκτης</th><th>Λεπ.</th><th>Πόντ.</th><th>Ριμπ.</th><th>Ασίστ</th><th>3π</th><th>Π+Ρ+Α</th></tr>
      ${(m.players[t] || []).map(p => { const v = k => `${p.props[k].mu.toFixed(1)}<br><small class="muted">(${p.props[k].avg})</small>`;
        return `<tr${p.missing ? ' class="muted"' : ""}><td style="text-align:left">${p.missing ? "⛔ " : ""}${esc(p.name)}<br><small class="muted">${p.gp} αγ.</small></td><td>${p.min.toFixed(0)}</td><td>${v("pts")}</td><td>${v("reb")}</td><td>${v("ast")}</td><td>${v("fg3m")}</td><td>${v("pra")}</td></tr>`; }).join("")
        || `<tr><td colspan="7" class="muted">Δεν υπάρχουν στατιστικά παικτών.</td></tr>`}</table></div>`;
  }
  h += `<p class="note small">Οι αγορές παικτών (Over/Under πόντων, ριμπάουντ, ασίστ, τριπόντων, Π+Ρ+Α) είναι στην καρτέλα «Αγορές» → «Παίκτες».</p>`;
  c.innerHTML = h;
}

// ------------------------------------------------------------------ ευκαιρίες
let vMin = 0.62, vCat = "Όλα";
let FULL = [];
async function renderValue() {
  setTop("Ευκαιρίες");
  loading();
  FULL = await allFull();
  const mine = [];
  FULL = FULL.filter(sportOk);
  for (const m of FULL) for (const s of m.markets) {
    const o = odds[key(m, s)];
    if (o) mine.push({ m, s, o, ev: evOf(s.p, o) });
  }
  mine.sort((a, b) => b.ev - a.ev);
  let h = sportChips() + `<h3>Με τις αποδόσεις που έβαλες</h3>`;
  h += mine.length ? mine.map(x => `<div class="card match" data-id="${x.m.id}"><div class="mrow"><div class="teams"><div>${esc(x.s.sel)}</div>
    <div class="small muted" style="font-weight:400">${esc(x.s.group)} · ${esc(short(x.m.home))} – ${esc(short(x.m.away))}</div></div>
    <div style="text-align:right"><b style="color:${x.ev >= 0 ? "var(--acc)" : "var(--bad)"}">EV ${(x.ev * 100).toFixed(1)}%</b><br><span class="small muted">${pct(x.s.p)} · δίκαιη ${x.s.fair} · @${x.o}</span></div></div></div>`).join("")
    : `<div class="card note">Δεν έχεις βάλει ακόμα αποδόσεις. Άνοιξε έναν αγώνα → «Αγορές» και γράψε την απόδοση του bookmaker δίπλα στις επιλογές που σε ενδιαφέρουν.</div>`;
  h += `<h3>Ισχυρές προβλέψεις του μοντέλου</h3>
    <div class="card note warn">Υψηλή πιθανότητα ≠ αξία. Ψάξε στον bookmaker απόδοση <b>μεγαλύτερη από τη «δίκαιη»</b> και γράψ' τη στην εφαρμογή για να δεις αν αξίζει.</div>
    <div class="chips" style="margin-bottom:8px">${[...new Set([...(sport !== "basket" ? Object.keys(CATS) : []), ...(sport !== "football" ? Object.keys(BCATS) : [])])].map(k => `<button class="chip" data-vc="${k}" style="${k === vCat ? "border-color:var(--acc);color:var(--txt)" : ""}">${k}</button>`).join("")}</div>
    <div class="card"><label class="small muted">Ελάχιστη πιθανότητα: <b id="vminl">${pct(vMin)}</b></label>
    <input type="range" min="0.5" max="0.82" step="0.01" value="${vMin}" id="vmin" style="width:100%"></div><div id="strong"></div>`;
  view.innerHTML = h;
  view.querySelectorAll(".match").forEach(c => c.onclick = () => location.hash = `m/${c.dataset.id}/picks`);
  view.querySelectorAll("[data-vc]").forEach(b => b.onclick = () => { vCat = b.dataset.vc; renderValue(); });
  bindSport(renderValue);
  const r = $("#vmin");
  r.oninput = () => { vMin = +r.value; $("#vminl").textContent = pct(vMin); drawStrong(); };
  drawStrong();
}
function drawStrong() {
  const rows = [];
  for (const m of FULL) {
    const best = {};
    for (const s of m.markets) {
      if (s.p < vMin || s.p > 0.82 || !inCat(m, vCat, s.group) || /Διπλή|Ακριβώς|Ακριβές/.test(s.group + s.sel)) continue;
      if (!best[s.group] || s.p > best[s.group].p) best[s.group] = s;
    }
    const picks = Object.values(best).sort((a, b) => b.p - a.p).slice(0, 6);
    if (picks.length) rows.push({ m, picks });
  }
  $("#strong").innerHTML = rows.map(({ m, picks }) => `<div class="card match" data-id="${m.id}"><div class="small muted">${fmtDay(m.date)} ${fmtTime(m.date)}</div>
    <b>${esc(m.home)} – ${esc(m.away)}</b>${picks.map(s => `<div class="mrow" style="justify-content:space-between;margin-top:6px;font-size:13px">
    <span>${esc(s.sel)} <span class="muted small">· ${esc(s.group)}</span></span><span style="white-space:nowrap"><b>${pct(s.p)}</b> <span class="muted">≥${s.fair}</span></span></div>`).join("")}</div>`).join("")
    || `<p class="muted center pad">Καμία επιλογή με αυτά τα φίλτρα.</p>`;
  $("#strong").querySelectorAll(".match").forEach(c => c.onclick = () => location.hash = `m/${c.dataset.id}/picks`);
}

// ------------------------------------------------------------------ στοιχήματα
function addBet(m, s) {
  const o = odds[key(m, s)];
  const kl = kellyOf(s.p, o) * settings.kelly * settings.bankroll;
  const sh = $("#sheet");
  sh.hidden = false;
  sh.innerHTML = `<div class="box"><b>${esc(s.sel)}</b><div class="small muted">${esc(s.group)} · ${esc(m.home)} – ${esc(m.away)}</div>
    <label>Απόδοση</label><input id="bo" inputmode="decimal" value="${o}">
    <label>Ποσό (€) – προτεινόμενο ${kl.toFixed(2)}€</label><input id="bs" inputmode="decimal" value="${Math.max(kl, 0).toFixed(2)}">
    <div class="row"><button class="btn ghost" id="bc">Άκυρο</button><button class="btn" id="bk">Αποθήκευση</button></div></div>`;
  sh.onclick = e => { if (e.target === sh) sh.hidden = true; };
  $("#bc").onclick = () => sh.hidden = true;
  $("#bk").onclick = () => {
    bets.unshift({ id: Date.now(), mid: m.id, date: m.date, match: `${m.home} – ${m.away}`, group: s.group, sel: s.sel, p: s.p,
      odds: parseFloat($("#bo").value.replace(",", ".")), stake: parseFloat($("#bs").value.replace(",", ".")) || 0, status: "open" });
    store.set("bets", bets);
    sh.hidden = true;
    alert("Αποθηκεύτηκε στα «Στοιχήματα».");
  };
}
function renderBets() {
  setTop("Τα στοιχήματά μου");
  const settled = bets.filter(b => b.status !== "open");
  const staked = settled.reduce((a, b) => a + (b.status === "void" ? 0 : b.stake), 0);
  const profit = settled.reduce((a, b) => a + (b.status === "won" ? b.stake * (b.odds - 1) : b.status === "lost" ? -b.stake : 0), 0);
  const won = settled.filter(b => b.status === "won").length, dec = settled.filter(b => b.status !== "void").length;
  const expProfit = settled.filter(b => b.status !== "void").reduce((a, b) => a + b.stake * (b.p * b.odds - 1), 0);
  let h = `<div class="kpi"><div><b style="color:${profit >= 0 ? "var(--acc)" : "var(--bad)"}">${profit >= 0 ? "+" : ""}${profit.toFixed(2)}€</b><span>Κέρδος</span></div>
    <div><b>${staked ? (100 * profit / staked).toFixed(1) : "0"}%</b><span>ROI</span></div><div><b>${dec ? Math.round(100 * won / dec) : 0}%</b><span>Επιτυχία (${won}/${dec})</span></div></div>
    <div class="card note small">Αναμενόμενο κέρδος βάσει μοντέλου για τα κλεισμένα: ${expProfit >= 0 ? "+" : ""}${expProfit.toFixed(2)}€. Αν το πραγματικό είναι κοντά ή πάνω, το μοντέλο «δουλεύει». Χρειάζονται 200+ στοιχήματα για ασφαλή συμπεράσματα.</div>
    <div class="card"><label class="small muted">Κεφάλαιο (bankroll) €</label><input id="bk" inputmode="decimal" class="search" value="${settings.bankroll}">
    <label class="small muted">Κλάσμα Kelly (0.25 = συντηρητικό)</label><input id="kf" inputmode="decimal" class="search" value="${settings.kelly}">
    <label class="small muted">Ελάχιστο EV % για πράσινο</label><input id="me" inputmode="decimal" class="search" value="${settings.minEv}"></div>`;
  h += bets.map(b => `<div class="card"><div class="mrow" style="justify-content:space-between"><b>${esc(b.sel)}</b><span>@${b.odds} · ${b.stake}€</span></div>
    ${b.legs ? `<div class="legs">${b.legs.map(l => `<div>• <b>${esc(l.sel)}</b> <span class="muted">@${l.odds} · ${esc(l.group)} · ${esc(l.match)}</span></div>`).join("")}</div>` : ""}
    <div class="small muted">${esc(b.group)} · ${esc(b.match)} · ${new Date(b.date).toLocaleDateString("el-GR")} · μοντέλο ${pct(b.p)} · EV ${((b.p * b.odds - 1) * 100).toFixed(1)}%</div>
    <div class="row" style="margin-top:8px">${b.status === "open" ? `<button class="btn" data-s="won" data-b="${b.id}">Κέρδισε</button><button class="btn red" data-s="lost" data-b="${b.id}">Έχασε</button><button class="btn ghost" data-s="void" data-b="${b.id}">Επιστροφή</button>`
      : `<span class="pill">${{ won: "✅ Κέρδισε", lost: "❌ Έχασε", void: "↩️ Επιστροφή" }[b.status]}</span><button class="btn ghost" data-s="open" data-b="${b.id}">Αναίρεση</button>`}
      <button class="btn ghost" data-del="${b.id}">🗑</button></div></div>`).join("") || `<p class="muted center pad">Κανένα στοίχημα ακόμα.</p>`;
  view.innerHTML = h;
  const sv = () => { settings = { bankroll: +$("#bk").value.replace(",", ".") || 100, kelly: +$("#kf").value.replace(",", ".") || 0.25, minEv: +$("#me").value.replace(",", ".") || 0 }; store.set("settings", settings); };
  ["#bk", "#kf", "#me"].forEach(s => $(s).onchange = sv);
  view.querySelectorAll("[data-s]").forEach(b => b.onclick = () => { bets.find(x => x.id == b.dataset.b).status = b.dataset.s; store.set("bets", bets); renderBets(); });
  view.querySelectorAll("[data-del]").forEach(b => b.onclick = () => { if (confirm("Διαγραφή;")) { bets = bets.filter(x => x.id != b.dataset.del); store.set("bets", bets); renderBets(); } });
}

// ------------------------------------------------------------------ βαθμολογία / μοντέλο
let tabLg = "epl";
async function renderTable() {
  setTop("Βαθμολογία");
  loading();
  const L = await loadLeague(tabLg);
  const hasXg = L.table.some(r => r.xgf > 0);
  if (L.sport === "basket") {
    view.innerHTML = leagueChips(tabLg, "data-tl", false) + (L.table.length ? `<div class="card scroll"><table><tr><th>#</th><th>Ομάδα</th><th>Αγ</th><th>Ν-Η</th><th>Πόντοι</th><th>Διαφ.</th></tr>
      ${L.table.map((r, i) => `<tr><td>${i + 1}</td><td>${esc(short(r.team))}</td><td>${r.p}</td><td><b>${r.w}-${r.l}</b></td><td>${r.pf}:${r.pa}</td><td>${r.diff > 0 ? "+" : ""}${r.diff}</td></tr>`).join("")}</table></div>
      <p class="note small">Κανονική περίοδος, σεζόν ${esc(L.season)}.</p>` : `<p class="muted center pad">Δεν υπάρχει βαθμολογία ακόμα.</p>`);
    view.querySelectorAll("[data-tl]").forEach(b => b.onclick = () => { tabLg = b.dataset.tl; renderTable(); });
    return;
  }
  view.innerHTML = leagueChips(tabLg, "data-tl", false) + (L.table.length ? `<div class="card scroll"><table><tr><th>#</th><th>Ομάδα</th><th>Αγ</th><th>Ν-Ι-Η</th><th>Γκολ</th>${hasXg ? "<th>xG</th>" : ""}<th>Βαθ</th></tr>
    ${L.table.map((r, i) => `<tr><td>${i + 1}</td><td>${esc(short(r.team))}</td><td>${r.p}</td><td>${r.w}-${r.d}-${r.l}</td><td>${r.gf}:${r.ga}</td>${hasXg ? `<td>${r.xgf}:${r.xga}</td>` : ""}<td><b>${r.pts}</b></td></tr>`).join("")}</table></div>
    ${L.league.startsWith("ue") || L.league === "ucl" ? `<p class="note small">Βαθμολογία φάσης πρωταθλήματος (league phase).</p>` : ""}` : `<p class="muted center pad">Δεν υπάρχει βαθμολογία ακόμα.</p>`);
  view.querySelectorAll("[data-tl]").forEach(b => b.onclick = () => { tabLg = b.dataset.tl; renderTable(); });
}
let infoLg = "epl";
async function renderInfo() {
  setTop("Το μοντέλο");
  loading();
  const L = await loadLeague(infoLg);
  const b = L.backtest, mo = L.model;
  if (L.sport === "basket") return renderBInfo(L);
  let h = leagueChips(infoLg, "data-il", false) + `<div class="card note">Τελευταία ενημέρωση: <b>${new Date(D.updated).toLocaleString("el-GR")}</b><br>
    Αγώνες στη βάση: ${mo.n_matches} (με επίσημο xG: ${mo.xg_real}) · Πλεονέκτημα έδρας: ×${mo.home_adv} · Γκολ στο 1ο ημίχρονο: ${pct(mo.goal_first_half_share)}<br>
    Τραυματισμοί: ${mo.injuries ? "ναι (Fantasy Premier League)" : "δεν υπάρχουν δωρεάν δεδομένα – μόνο για αγγλικές ομάδες"}
    ${["ucl", "uel", "uecl"].includes(L.league) ? `<br><br>Οι τρεις ευρωπαϊκές διοργανώσεις έχουν <b>κοινό μοντέλο</b> (${mo.n_matches} ευρωπαϊκοί αγώνες από το 2024), ώστε να συγκρίνονται ομάδες από διαφορετικά πρωταθλήματα. Ομάδες με λίγους ευρωπαϊκούς αγώνες είναι λιγότερο αξιόπιστες (⚠️).` : ""}</div>`;
  if (b) {
    h += `<h3>Έλεγχος ακρίβειας (${b.matches} παλιοί αγώνες)</h3><div class="card note">Το μοντέλο εκπαιδεύτηκε κάθε φορά μόνο με δεδομένα πριν από κάθε αγώνα.<br><br>
      Log-loss 1X2 (μικρότερο = καλύτερο):<br>• Μοντέλο: <b>${b.logloss_model}</b>${b.logloss_bookmaker ? `<br>• Ίδιοι αγώνες – μοντέλο: <b>${b.logloss_model_vs}</b>, αποδόσεις κλεισίματος bookmaker: <b>${b.logloss_bookmaker}</b>` : ""}<br>• Τυχαία μαντεψιά: ${b.logloss_uniform}<br><br>
      Οι bookmakers στο κλείσιμο είναι πολύ δύσκολο να κερδηθούν· όσο πιο κοντά τους, τόσο καλύτερα. Αξία βρίσκεται συνήθως νωρίς (πριν κινηθούν οι αποδόσεις) και σε δευτερεύουσες αγορές (κόρνερ, κάρτες, σουτ).</div>
      <h3>Βαθμονόμηση</h3><div class="card"><table><tr><th>Πρόβλεψη</th><th></th><th>Αγώνες</th><th>Πραγματικό</th></tr>${b.calibration.map(c => `<tr><td>${c.range}</td><td></td><td>${c.n}</td><td><b>${c.hit}%</b></td></tr>`).join("")}</table></div>`;
  }
  h += `<h3>Πώς δουλεύει</h3><div class="card note">• <b>Γκολ</b>: μοντέλο Poisson/Dixon-Coles με δύναμη επίθεσης/άμυνας κάθε ομάδας, από μείγμα xG (${mo.xg_weight * 100}%) και πραγματικών γκολ, με μεγαλύτερο βάρος στους πρόσφατους αγώνες. Όπου δεν υπάρχει xG εκτιμάται από τα σουτ.<br>
    • <b>Έδρα</b>, <b>φόρμα</b> (μέσω χρονικής απόσβεσης), <b>απουσίες</b> (από FPL: μερίδιο xG+xA ή λεπτών των απόντων).<br>
    • <b>Ημίχρονα / λεπτά γκολ</b>: από την κατανομή των λεπτών όλων των γκολ, ανά ομάδα.<br>
    • <b>Κόρνερ, κάρτες, σουτ, φάουλ, οφσάιντ, πάσες, τάκλιν</b>: ίδιο μοντέλο ανά μέγεθος με αρνητική διωνυμική κατανομή. Κάρτες προσαρμόζονται στον διαιτητή όταν είναι γνωστός.<br>
    • <b>Δίκαιη απόδοση</b> = 1 / πιθανότητα. <b>EV</b> = πιθανότητα × απόδοση − 1.<br><br>
    Πηγές: football-data.co.uk, ESPN, Fantasy Premier League. Δεν υπάρχουν δωρεάν δεδομένα για αουτ (πλάγια).<br><br>
    ⚠️ Τα μοντέλα κάνουν λάθη. Στοιχημάτισε υπεύθυνα και μόνο ποσά που αντέχεις να χάσεις.</div>`;
  view.innerHTML = h;
  view.querySelectorAll("[data-il]").forEach(b => b.onclick = () => { infoLg = b.dataset.il; renderInfo(); });
}

function renderBInfo(L) {
  const b = L.backtest, mo = L.model;
  let h = leagueChips(infoLg, "data-il", false) + `<div class="card note">Τελευταία ενημέρωση: <b>${new Date(D.updated).toLocaleString("el-GR")}</b><br>
    Αγώνες στη βάση: ${mo.n_matches} (με πλήρες box score: ${mo.with_box}) · Ρυθμός: ${mo.pace ?? "–"} κατοχές/αγώνα · Πλεονέκτημα έδρας: +${mo.home_adv ?? "–"} πόντοι<br>
    Τυπική απόκλιση διαφοράς: ±${mo.sd_margin} · συνόλου: ±${mo.sd_total} πόντοι<br>
    Μερίδιο πόντων ανά δεκάλεπτο: ${mo.qshare.map((x, i) => `${i + 1}ο ${pct(x)}`).join(" · ")}</div>`;
  if (b) {
    h += `<h3>Έλεγχος ακρίβειας (${b.matches} παλιοί αγώνες)</h3><div class="card note">Το μοντέλο εκπαιδεύτηκε κάθε φορά μόνο με δεδομένα πριν από κάθε αγώνα.<br><br>
      • Σωστός νικητής: <b>${b.winner_hit}%</b><br>
      • Log-loss νικητή: <b>${b.logloss_model}</b> (μόνο με το ποσοστό νικών γηπεδούχων: ${b.logloss_home_rate} · μικρότερο = καλύτερο)<br>
      • Μέσο λάθος στη διαφορά: <b>${b.mae_margin}</b> πόντοι<br>
      • Μέσο λάθος στο σύνολο: <b>${b.mae_total}</b> πόντοι (με τον μέσο όρο: ${b.mae_total_naive})<br>
      • Πραγματικό σύνολο πάνω από την πρόβλεψη: ${b.over_hit}% (ιδανικά ~50%)<br><br>
      Δεν υπάρχουν δωρεάν ιστορικές αποδόσεις μπάσκετ για σύγκριση με bookmaker.</div>
      <h3>Βαθμονόμηση (νικητής)</h3><div class="card"><table><tr><th>Πρόβλεψη</th><th></th><th>Αγώνες</th><th>Πραγματικό</th></tr>${b.calibration.map(c => `<tr><td>${c.range}</td><td></td><td>${c.n}</td><td><b>${c.hit}%</b></td></tr>`).join("")}</table></div>`;
  }
  h += `<h3>Πώς δουλεύει</h3><div class="card note">• <b>Πόντοι</b> = ρυθμός (κατοχές) × αποδοτικότητα (πόντοι ανά 100 κατοχές). Κάθε ομάδα έχει δείκτη επίθεσης, άμυνας και ρυθμού, με μεγαλύτερο βάρος στους πρόσφατους αγώνες και πλεονέκτημα έδρας.<br>
    • <b>Χάντικαπ / σύνολα / πόντοι ομάδας</b>: κανονική κατανομή με διασπορά που μετρήθηκε στα πραγματικά αποτελέσματα.<br>
    • <b>Ημίχρονα και δεκάλεπτα</b>: από το πραγματικό μερίδιο πόντων κάθε δεκαλέπτου και τη διασπορά του.<br>
    • <b>Ριμπάουντ, ασίστ, τρίποντα, κλεψίματα, κοψίματα, λάθη, φάουλ, βολές</b>: ίδιο μοντέλο επίθεσης/άμυνας ανά στατιστικό.<br>
    • <b>Παίκτες</b>: λεπτά × απόδοση ανά λεπτό (τελευταίοι 12 αγώνες), προσαρμοσμένα στο τι επιτρέπει ο αντίπαλος.<br><br>
    Πηγές: επίσημο API της EuroLeague, esake.gr. Δεν υπάρχουν δωρεάν δεδομένα τραυματισμών για το μπάσκετ.<br><br>
    ⚠️ Τα μοντέλα κάνουν λάθη. Στοιχημάτισε υπεύθυνα και μόνο ποσά που αντέχεις να χάσεις.</div>`;
  view.innerHTML = h;
  view.querySelectorAll("[data-il]").forEach(b => b.onclick = () => { infoLg = b.dataset.il; renderInfo(); });
}

// ------------------------------------------------------------------ κουπόνι (παρολί)
const inSlip = k => slip.some(x => x.key === k);
function toggleSlip(m, s) {
  if (!s) return;
  const k = key(m, s);
  if (inSlip(k)) slip = slip.filter(x => x.key !== k);
  else slip.push({ key: k, mid: m.id, league: m.league, date: m.date, match: `${m.home} – ${m.away}`, group: s.group, sel: s.sel, p: s.p_eff ?? s.p, fair: s.fair });
  store.set("slip", slip);
  slipBar();
}
const legOdds = l => odds[l.key] || estOdds(l.fair);
function slipTotals() {
  const tot = slip.reduce((a, l) => a * legOdds(l), 1), p = slip.reduce((a, l) => a * l.p, 1);
  return { tot, p, ev: p * tot - 1 };
}
function slipBar() {
  let el = $("#slipbar");
  if (!el) { el = document.createElement("button"); el.id = "slipbar"; document.body.appendChild(el); el.onclick = openSlip; }
  el.hidden = !slip.length;
  if (!slip.length) return;
  const { tot } = slipTotals();
  el.innerHTML = `🎟️ Κουπόνι <b>${slip.length}</b> · @${tot.toFixed(2)}`;
}
function openSlip() {
  const sh = $("#sheet");
  sh.hidden = false;
  const draw = () => {
    if (!slip.length) { sh.hidden = true; slipBar(); return; }
    const { tot, p, ev } = slipTotals();
    const allMine = slip.every(l => odds[l.key]);
    const mids = slip.map(l => l.mid), dup = mids.length !== new Set(mids).size;
    const stake = slip.every(l => odds[l.key]) ? settings.bankroll * Math.max(0, kellyOf(p, tot)) * settings.kelly : 0;
    sh.innerHTML = `<div class="box slip"><div class="mrow" style="justify-content:space-between"><b class="ttl">🎟️ Το κουπόνι μου (${slip.length})</b><button class="btn ghost" id="sclr">Άδειασμα</button></div>
      <div class="slist">${slip.map((l, i) => `<div class="sleg"><div style="min-width:0"><b>${esc(l.sel)}</b><div class="small muted">${esc(l.group)} · ${esc(l.match)} · ${fmtDayShort(l.date)} ${fmtTime(l.date)}</div>
        <div class="small muted">μοντέλο ${pct(l.p)} · δίκαιη ${l.fair.toFixed(2)}${odds[l.key] ? "" : ` · εκτίμηση ${estOdds(l.fair).toFixed(2)}`}</div></div>
        <div class="sr"><input inputmode="decimal" data-so="${i}" placeholder="${estOdds(l.fair).toFixed(2)}" value="${odds[l.key] ?? ""}"><button class="icon-btn" data-sx="${i}" aria-label="Αφαίρεση">×</button></div></div>`).join("")}</div>
      ${dup ? `<div class="small" style="color:var(--bad);margin-top:6px">⚠️ Δύο επιλογές από τον ίδιο αγώνα: συνδέονται μεταξύ τους, οπότε η συνολική πιθανότητα δεν είναι ακριβής (και πολλοί bookmakers δεν το επιτρέπουν).</div>` : ""}
      <div class="kpi" style="margin-top:12px"><div><b>${tot.toFixed(2)}</b><span>Συνολική απόδοση</span></div><div><b>${pct(p)}</b><span>Πιθανότητα</span></div>${allMine ? `<div><b style="color:${ev >= 0 ? "var(--mint)" : "var(--bad)"}">${ev >= 0 ? "+" : ""}${(ev * 100).toFixed(1)}%</b><span>EV</span></div>` : `<div><b>${slip.reduce((a, l) => a * l.fair, 1).toFixed(2)}</b><span>Δίκαιη</span></div>`}</div>
      <div class="small muted">Γράψε τις αποδόσεις του bookmaker σου. Όπου είναι κενό χρησιμοποιείται εκτίμηση (δίκαιη × ${MARGIN}). Το EV και το προτεινόμενο ποσό εμφανίζονται όταν γράψεις όλες τις αποδόσεις. Αξίζει όταν η συνολική απόδοση είναι πάνω από τη δίκαιη.</div>
      <label>Ποσό (€)${stake > 0 ? ` – προτεινόμενο ${stake.toFixed(2)}€` : ""}</label><input id="sst" inputmode="decimal" value="${(stake > 0 ? stake : 1).toFixed(2)}">
      <div class="row"><button class="btn ghost" id="scl">Κλείσιμο</button><button class="btn" id="ssv">Αποθήκευση στοιχήματος</button></div></div>`;
    sh.querySelectorAll("[data-so]").forEach(i => i.onchange = () => { const v = parseFloat(i.value.replace(",", ".")); const k = slip[+i.dataset.so].key; if (v > 1) odds[k] = v; else delete odds[k]; store.set("odds", odds); draw(); });
    sh.querySelectorAll("[data-sx]").forEach(b => b.onclick = () => { slip.splice(+b.dataset.sx, 1); store.set("slip", slip); draw(); });
    $("#sclr").onclick = () => { if (confirm("Άδειασμα κουπονιού;")) { slip = []; store.set("slip", slip); draw(); route(); } };
    $("#scl").onclick = () => { sh.hidden = true; slipBar(); };
    $("#ssv").onclick = () => {
      const t = slipTotals();
      bets.unshift({ id: Date.now(), type: "parlay", date: slip.map(l => l.date).sort().slice(-1)[0], sel: slip.length === 1 ? slip[0].sel : `Παρολί ${slip.length} επιλογών`,
        group: slip.length === 1 ? slip[0].group : "Κουπόνι", match: [...new Set(slip.map(l => l.match))].join(" / "), p: t.p, odds: Math.round(t.tot * 100) / 100,
        stake: parseFloat($("#sst").value.replace(",", ".")) || 0, status: "open",
        legs: slip.map(l => ({ sel: l.sel, group: l.group, match: l.match, odds: legOdds(l), p: l.p })) });
      store.set("bets", bets);
      slip = []; store.set("slip", slip);
      sh.hidden = true; slipBar();
      alert("Αποθηκεύτηκε στα «Στοιχήματα».");
      route();
    };
  };
  sh.onclick = e => { if (e.target === sh) { sh.hidden = true; slipBar(); } };
  draw();
}

// ------------------------------------------------------------------ κουπόνια της ημέρας
let cpDay = 0;
const KIND = { single: ["🎯", "var(--sky)"], double: ["✌️", "var(--mint)"], treble: ["🍭", "var(--lilac)"], fun: ["🎉", "var(--pink)"] };
function renderCoupons() {
  setTop("Κουπόνια της ημέρας");
  const C = D.coupons, days = C?.days || [];
  if (!days.length) { view.innerHTML = `<p class="muted center pad">Δεν υπάρχουν αρκετοί αγώνες με αξιόπιστα δεδομένα τις επόμενες μέρες.</p>`; return; }
  if (cpDay >= days.length) cpDay = 0;
  const d = days[cpDay];
  let h = `<div class="seg sp">${days.map((x, i) => `<button data-cd="${i}" class="${i === cpDay ? "on" : ""}">${i === 0 && x.day === dayKey(new Date()) ? "Σήμερα" : fmtDayShort(x.day + "T12:00") + " " + x.day.slice(8)}</button>`).join("")}</div>
    <div class="card note small">Τα σημεία διαλέγονται μαθηματικά: μεγάλη πιθανότητα του μοντέλου, εκεί που ο αγώνας ξεχωρίζει από έναν μέσο αγώνα, ένα σημείο ανά αγώνα (${d.matches} αγώνες με αξιόπιστα δεδομένα αυτή τη μέρα). Η <b>εκτιμώμενη απόδοση</b> είναι λίγο κάτω από τη δίκαιη (×${C.margin}), όπως δίνουν συνήθως οι bookmakers. Αν βρεις μεγαλύτερη, ακόμα καλύτερα.</div>`;
  for (const [ci, c] of d.coupons.entries()) {
    const [ic, col] = KIND[c.kind] || ["🎟️", "var(--pink)"];
    h += `<div class="card cpn" style="border-top:6px solid ${col}"><div class="mrow" style="justify-content:space-between"><div class="cpt">${ic} ${esc(c.title)}</div>
      <div style="text-align:right"><div class="cpo">@${c.odds.toFixed(2)}</div><div class="small muted">δίκαιη ${c.fair.toFixed(2)}</div></div></div>
      <div class="small muted">${esc(c.note)}</div>
      ${c.legs.map(l => `<div class="cleg" data-id="${l.mid}"><div style="min-width:0"><div class="small muted">${LNAME(l.league).flag} ${fmtDayShort(l.date)} ${fmtTime(l.date)} · ${esc(short(l.home))} – ${esc(short(l.away))}</div>
        <b>${esc(l.sel)}</b> <span class="small muted">· ${esc(l.group)}</span><div class="small muted">${esc(l.why)}</div></div>
        <div class="tb-r"><b>${pct(l.p)}</b><div class="small muted">~${l.odds.toFixed(2)}</div></div></div>`).join("")}
      <div class="mrow" style="justify-content:space-between;margin-top:10px"><span class="small">Πιθανότητα να βγει: <b>${pct(c.p)}</b></span>
        <button class="btn" data-cadd="${ci}">+ Στο κουπόνι μου</button></div></div>`;
  }
  h += `<p class="note small">Οι πιθανότητες πολλαπλασιάζονται: μια τριάδα με 70% ανά σημείο βγαίνει ~34%. Το funbet είναι για μικρά ποσά. Στοιχημάτισε υπεύθυνα.</p>`;
  view.innerHTML = h;
  view.querySelectorAll("[data-cd]").forEach(b => b.onclick = () => { cpDay = +b.dataset.cd; renderCoupons(); });
  view.querySelectorAll(".cleg").forEach(r => r.onclick = () => location.hash = `m/${r.dataset.id}/picks`);
  view.querySelectorAll("[data-cadd]").forEach(b => b.onclick = () => {
    for (const l of d.coupons[+b.dataset.cadd].legs) {
      const k = `${l.mid}|${l.group}|${l.sel}`;
      if (!inSlip(k)) slip.push({ key: k, mid: l.mid, league: l.league, date: l.date, match: `${l.home} – ${l.away}`, group: l.group, sel: l.sel, p: l.p, fair: l.fair });
    }
    store.set("slip", slip); slipBar(); openSlip();
  });
}

// ------------------------------------------------------------------ router
function route() {
  if (!D) return;
  const [p, id, tab] = location.hash.slice(1).split("/");
  window.scrollTo(0, 0);
  slipBar();
  if (p === "m") renderMatch(id, tab || "picks");
  else if (p === "value") renderValue();
  else if (p === "coupons") renderCoupons();
  else if (p === "bets") renderBets();
  else if (p === "table") renderTable();
  else if (p === "info") renderInfo();
  else renderMatches();
}
window.onhashchange = route;
$("#back").onclick = () => history.length > 1 ? history.back() : (location.hash = "matches");
document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => location.hash = b.dataset.nav);

fetch("data/index.json", { cache: "no-cache" }).then(r => r.json()).then(d => {
  D = d;
  $("#updated").textContent = "ενημ. " + new Date(d.updated).toLocaleDateString("el-GR", { day: "numeric", month: "short" });
  route();
}).catch(e => view.innerHTML = `<p class="center pad">Δεν φορτώθηκαν τα δεδομένα.<br><span class="muted small">${esc(e)}</span></p>`);

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
