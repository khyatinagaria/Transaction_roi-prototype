const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const OUT = ["success", "wrong", "looped", "errored", "no_answer", "unclassified"];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const words = s => esc(String(s).replace(/_/g, " ").replace(/\b(llm|api|erp|edi|his|ivr|ai|opd|ipd|ocr)\b/g, m => m.toUpperCase()).replace("whatsapp", "WhatsApp"));
const OPS = {gte: "is at least", gt: "is more than", lte: "is at most", lt: "is less than", eq: "is", ne: "differs from", in: "is one of"};
const plain = rule => words(rule.replace(/ (gte|gt|lte|lt|eq|ne|in) /g, (m, o) => ` ${OPS[o]} `).replace(/ AND /g, " and ").replace(/[\[\]']/g, ""));
const title = s => { s = words(s); return s === "ecommerce" ? "E-commerce" : s[0].toUpperCase() + s.slice(1); };
const usd = (v, d = Math.abs(v) < 1000 ? 2 : 0) => (v < -0.004 ? "−" : "") + "$" + Math.abs(v).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
const pct = v => v == null ? "n/a" : (Math.round(v * 100) < 0 ? "−" : "") + Math.abs(Math.round(v * 100)).toLocaleString("en-US") + "%";
const sign = v => v < 0 ? "neg" : "pos";
const st = {view: "overview", by: "industry", period: "week", pick: null};

/* Requests go to the local server, or through Streamlit when hosted there */
const hosted = new URLSearchParams(location.search).has("streamlitUrl");
const bridge = {queue: [], sent: null, n: 0, run: Date.now().toString(36)};
const tell = (type, more) => parent.postMessage({isStreamlitMessage: true, type, ...more}, "*");
function flush() {                        // one batch at a time, so no request is overwritten
  if (bridge.sent || !bridge.queue.length) return;
  bridge.sent = {id: `${bridge.run}-${++bridge.n}`, items: bridge.queue.splice(0)};
  tell("streamlit:setComponentValue", {dataType: "json", value: {id: bridge.sent.id, requests: bridge.sent.items.map(({path, body}) => ({path, body}))}});
}
if (hosted) {
  document.documentElement.classList.add("hosted");   // Streamlit blocks page scrolling, so the body scrolls instead
  addEventListener("message", e => {
    if (e.source !== parent || e.data.type !== "streamlit:render") return;
    const a = e.data.args.answers;
    if (!a || !bridge.sent || a.id !== bridge.sent.id) return;
    const {items} = bridge.sent; bridge.sent = null;
    items.forEach((q, i) => a.results[i].ok ? q.done(a.results[i].data) : q.fail(Error(a.results[i].data.error)));
    flush();
  });
  tell("streamlit:componentReady", {apiVersion: 1}); tell("streamlit:setFrameHeight", {height: 900});
}
async function api(path, body) {
  if (hosted) return new Promise((done, fail) => { bridge.queue.push({path, body: body ?? null, done, fail}); flush(); });
  const r = await fetch("/api/" + path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  const j = await r.json();
  if (!r.ok) throw Error(j.error);
  return j;
}
function query(extra = {}) {
  const q = new URLSearchParams(extra);
  for (const k of ["industry", "channel", "team", "from", "to"]) { const v = $("#f-" + k).value; if (v && !q.has(k)) q.set(k, v); }
  return q;
}
function options(sel, list, all) {
  const old = sel.value;
  sel.innerHTML = `<option value="">${all}</option>` + list.map(v => `<option value="${esc(v)}">${title(v)}</option>`).join("");
  sel.value = list.includes(old) ? old : "";
  return sel.value === old;
}
const stamp = o => `<div class="stamp ${o === "success" ? "ok" : o === "unclassified" ? "na" : ""}">${words(o)}</div>`;

/* ---------- overview ---------- */
async function overview() {
  const d = await api("overview?" + query({by: st.by, period: st.period, swing: $("#swing").value / 100}));
  options($("#f-industry"), d.industries, "All");
  const same = options($("#f-channel"), d.channels, "All") & options($("#f-team"), d.teams, "All");
  if (!same) return overview();
  for (const k of ["#f-from", "#f-to"]) [$(k).min, $(k).max] = d.dates;
  const t = d.total;
  $("#ov-body").hidden = !t;
  if (!t) { $("#headline").textContent = "No transactions match these filters."; $("#lede").textContent = "Widen the dates or clear the filters."; $("#bill").innerHTML = ""; return; }
  const won = t.net_return >= 0, ok = pct(t.success_rate);
  $("#headline").textContent = won ? `${ok} of transactions succeed, and the business makes ${usd(t.net_return, 0)}.` : `${ok} of transactions succeed. The business still loses ${usd(-t.net_return, 0)}.`;
  const fails = OUT.slice(1), share = d.upside ? -t.net_return / d.upside : 0;
  $("#lede").textContent = won ? `Each dollar spent returns ${usd(1 + t.roi)}. Failures still leave up to ${usd(d.upside, 0)} on the table.`
    : share <= 1 ? `A success rate hides what failures cost. Fixing about ${Math.max(1, Math.ceil(share * 100))}% of them would be enough to break even.` : "Even with every failure fixed, this group would not break even. Its costs are too high for the value it earns.";
  $("#bill").innerHTML = `<div class="rec print"><h3>${$("#f-industry").value ? title($("#f-industry").value) : "All industries"}</h3>
    <div class="meta">${t.transactions.toLocaleString("en-US")} transactions</div>
    <dl><dt>Value earned</dt><dd>${usd(t.earned, 0)}</dd><dt>Penalties</dt><dd>${usd(t.penalties, 0)}</dd>
    <dt>Infrastructure</dt><dd>${usd(-t.infra_cost, 0)}</dd><dt>Labour</dt><dd>${usd(-t.labour_cost, 0)}</dd></dl>
    <dl class="sum"><dt>Net return</dt><dd class="${sign(t.net_return)}">${usd(t.net_return, 0)}</dd><dt>ROI</dt><dd class="${sign(t.net_return)}">${pct(t.roi)}</dd></dl>
    <div class="meta">ROI = net return ÷ total cost</div></div>`;

  const cell = {}; d.cells.forEach(c => cell[c[st.by] + "|" + c.outcome] = c);
  const cols = OUT.concat([...new Set(d.cells.map(c => c.outcome))].filter(o => !OUT.includes(o)));
  $("#map").innerHTML = `<tr><th></th>${cols.map(o => `<th>${title(o)}</th>`).join("")}<th>Net return</th><th>ROI</th></tr>` +
    d.groups.sort((a, b) => b.roi - a.roi).map(g => `<tr data-go="${esc(g[st.by])}"><th><button>${title(g[st.by])}</button></th>` + cols.map(o => {
      const c = cell[g[st.by] + "|" + o];
      if (!c) return "<td></td>";
      const a = Math.min(1, Math.abs(c.net_return) / g.total_cost), n = c.net_return;
      const bg = `color-mix(in srgb, var(--${n < 0 ? "loss" : "gain"}) ${Math.round(5 + a * 57)}%, white)`;
      return `<td style="background:${bg}" data-tip="${title(g[st.by])}, ${words(o)}\n${c.transactions} transactions\nNet ${usd(n)}\nROI ${pct(c.roi)}">${usd(n, 0)}</td>`;
    }).join("") + `<td>${usd(g.net_return, 0)}</td><td class="roi ${sign(g.net_return)}">${pct(g.roi)}</td></tr>`).join("");
  $$("#map [data-go]").forEach(r => r.onclick = () => {
    if (st.by === "journey") return;
    $("#f-" + st.by).value = r.dataset.go;
    if (st.by === "industry") { st.by = "channel"; }
    refresh(); (hosted ? document.body : window).scrollTo({top: 0, behavior: "smooth"});
  });

  const top = d.fixes[0]?.upside || 1;
  $("#fixes").innerHTML = d.fixes.map(f => `<li><span>${title(f.outcome)} results in ${words(f.journey)}<br><small>${title(f.industry)}, ${words(f.channel)}, ${f.transactions} transactions</small></span><b>+${usd(f.upside, 0)}</b><div class="bar" style="width:${f.upside / top * 100}%"></div></li>`).join("") || "<li>No failures here.</li>";
  bars($("#trend"), d.trend); sure(d.sensitivity);
  $$("#by button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === st.by));
  $$("#period button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === st.period));
}
const day = s => new Date(s.length === 7 ? s + "-01T00:00" : s + "T00:00").toLocaleDateString("en-GB", s.length === 7 ? {month: "short", year: "numeric"} : {day: "numeric", month: "short"});
function niceStep(span) { const p = 10 ** Math.floor(Math.log10(span / 4)), m = span / 4 / p; return (m < 1.5 ? 1 : m < 3.5 ? 2 : m < 7.5 ? 5 : 10) * p; }
function scale(lo, hi, H) {
  lo = Math.min(0, lo); hi = Math.max(0, hi); if (lo === hi) hi = 1;
  const s = niceStep(hi - lo), a = Math.floor(lo / s) * s, b = Math.ceil(hi / s) * s, ticks = [];
  for (let v = a; v <= b + s / 2; v += s) ticks.push(Math.abs(v) < s / 1e6 ? 0 : v);
  return {y: v => 10 + (b - v) / (b - a) * (H - 40), ticks};
}
function bars(el, rows) {
  const W = 600, H = 520, L = 62, {y, ticks} = scale(Math.min(...rows.map(r => r.net_return)), Math.max(...rows.map(r => r.net_return)), H);
  const bw = (W - L) / rows.length, every = Math.ceil(rows.length / 6);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Net return by ${st.period}">` +
    ticks.map(v => `<line x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="${v ? "#e3e7f6" : "#1d1b54"}" stroke-width="${v ? 1 : 1.5}"/><text x="${L - 10}" y="${y(v) + 4}" text-anchor="end">${usd(v, v % 1 ? 1 : 0)}</text>`).join("") +
    rows.map((r, i) => { const h = Math.max(1.5, Math.abs(y(r.net_return) - y(0))), w = Math.min(34, bw * .74), x = L + bw * (i + .5) - w / 2;
      return `<rect x="${x}" y="${r.net_return < 0 ? y(0) : y(0) - h}" width="${w}" height="${h}" rx="${Math.min(2, w / 4)}" fill="var(--${r.net_return < 0 ? "loss" : "gain"})"/>
      <rect x="${L + bw * i}" y="0" width="${bw}" height="${H - 30}" fill="transparent" data-tip="${st.period === "week" ? "Week of " : ""}${day(r.period)}\nNet ${usd(r.net_return)}\nROI ${pct(r.roi)}\n${r.transactions} transactions"/>` +
      (i % every ? "" : `<text x="${L + bw * (i + .5)}" y="${H - 6}" text-anchor="middle">${day(r.period)}</text>`); }).join("") + "</svg>";
}

function sure(s) {
  $("#swing-o").textContent = Math.round(s.swing * 100) + "%";
  const flips = s.low < 0 && s.high > 0, word = s.net_return < 0 ? "loss" : "profit";
  $("#sure-line").innerHTML = `ROI could be anywhere from <b class="${sign(s.low)}">${pct(s.low)}</b> to <b class="${sign(s.high)}">${pct(s.high)}</b>. ` +
    (flips ? `That includes both profit and loss, so agree the numbers at the top of this table before acting.` : `It stays a ${word} across that whole range, so the conclusion holds.`);
  const max = s.drivers[0].effect, name = d => d.kind === "cost" ? `${title(d.name)} cost` : d.amount >= 0 ? `Value of ${words(d.name)}` : `${title(d.name)} penalty`;
  $("#drivers").innerHTML = `<tr><th>Assumption</th><th>Total now</th><th class="l">Effect on net return if off by ${Math.round(s.swing * 100)}%</th><th>Change that reaches break-even</th></tr>` + s.drivers.map(d =>
    `<tr><th>${name(d)}</th><td>${usd(d.amount, 0)}</td><td class="eff"><i style="width:${d.effect / max * 60}%"></i>±${usd(d.effect, 0)}</td><td>${d.breakeven == null ? "Not enough alone" : `${Math.abs(d.breakeven) < .01 ? "Under 1" : Math.round(Math.abs(d.breakeven) * 100).toLocaleString("en-US")}% ${d.breakeven > 0 ? "higher" : "lower"}`}</td></tr>`).join("");
}
$("#swing").oninput = () => { $("#swing-o").textContent = $("#swing").value + "%"; clearTimeout(st.sw); st.sw = setTimeout(async () => sure((await api("overview?" + query({swing: $("#swing").value / 100}))).sensitivity), 100); };

/* ---------- try a chat ---------- */
const CHATS = {
  "Stuck in a loop": "Customer: Where is my order?\nBot: Orders usually take 3 to 5 working days.\nCustomer: It has been 9 days. Where is my order?\nBot: Orders usually take 3 to 5 working days.\nCustomer: You are not listening, where is my order??\nBot: Orders usually take 3 to 5 working days.\nCustomer: Can you please just track my order\nBot: Orders usually take 3 to 5 working days.",
  "Solved first time": "Customer: I want a refund for the blue jacket\nBot: Done. Your refund will reach your card in 2 days.\nCustomer: Perfect, thank you!",
  "Wrong, then an error": "Customer: What size is the travel bag?\nBot: The travel bag costs $45.\nCustomer: That's not what I asked, I want the size\nBot: Something went wrong. Please try again later."
};
$("#c-samples").innerHTML = Object.keys(CHATS).map(k => `<button>${k}</button>`).join("");
$$("#c-samples button").forEach(b => b.onclick = () => { $("#c-text").value = CHATS[b.textContent]; chat(); });
$("#c-go").onclick = () => chat();
async function chat() {
  try {
    const d = await api("transcript", {text: $("#c-text").value}), t = d.total, n = t.transactions;
    $("#c-turns").innerHTML = d.rows.map(r => `<div class="turn"><p>${esc(r.message)}</p><p class="re">${esc(r.reply) || "No reply"}</p>
      <div><b class="${r.outcome === "success" ? "pos" : r.outcome === "unclassified" ? "" : "neg"}">${title(r.outcome)}</b> ${r.outcome === "looped" ? "asked " + (r.rule.match(/\d+/) || [3])[0] + " or more times" : esc(r.signal)}</div></div>`).join("");
    const worst = OUT.slice(1, 5).map(o => [d.rows.filter(r => r.outcome === o).reduce((a, r) => a + r.net_return, 0), o]).sort((a, b) => a[0] - b[0])[0];
    $("#c-out").innerHTML = `<div class="rec print"><h3>Your chat</h3><div class="meta">${n} request${n > 1 ? "s" : ""} to the bot</div>
      <dl>${d.rows.map((r, i) => `<dt>${i + 1}. ${title(r.outcome)}<small>${words(r.transaction_type)}, cost ${usd(r.total_cost)}</small></dt><dd>${usd(r.net_return)}</dd>`).join("")}</dl>
      <dl class="sum"><dt>Net return</dt><dd class="${sign(t.net_return)}">${usd(t.net_return)}</dd><dt>ROI</dt><dd class="${sign(t.net_return)}">${pct(t.roi)}</dd></dl>
      ${stamp(worst[0] < 0 ? worst[1] : d.rows.some(r => r.outcome === "success") ? "success" : "unclassified")}
      <div class="meta">Token use is estimated from the text. Config v${esc(d.rows[0].config_version)}, phrase list v${esc(d.adapter)}. Not saved.</div></div>`;
  } catch (e) { $("#c-turns").innerHTML = ""; $("#c-out").innerHTML = `<div class="rec"><h3>No receipt</h3><div class="meta">${esc(e.message)}</div></div>`; }
}

/* ---------- receipts ---------- */
async function receipts() {
  const q = query(); if ($("#r-outcome").value) q.set("outcome", $("#r-outcome").value); if ($("#r-search").value.trim()) q.set("search", $("#r-search").value.trim());
  const d = await api("transactions?" + q);
  $("#r-count").textContent = d.count ? `${d.count.toLocaleString("en-US")} found${d.count > 60 ? ", showing the first 60" : ""}` : "Nothing found. Check the ID or clear the filters above.";
  $("#r-list").innerHTML = d.rows.map((r, i) => `<button data-i="${i}"><span>${esc(r.transaction_id)}</span><span>${title(r.industry)}, ${words(r.transaction_type)}</span><span>${words(r.outcome)}</span><span class="${sign(r.net_return)}">${usd(r.net_return)}</span></button>`).join("");
  $$("#r-list button").forEach(b => b.onclick = () => showReceipt(d.rows[b.dataset.i], b));
  const at = Math.max(0, d.rows.findIndex(r => r.transaction_id === st.pick));
  if (d.rows.length) showReceipt(d.rows[at], $$("#r-list button")[at]); else $("#receipt").innerHTML = "";
}
async function showReceipt(b, btn) {
  st.pick = b.transaction_id;
  $$("#r-list button").forEach(x => x.toggleAttribute("aria-current", x === btn));
  const r = await api("receipt?" + new URLSearchParams({industry: b.industry, id: b.transaction_id}));
  if (st.pick !== r.transaction_id) return;
  $("#receipt").innerHTML = `<div class="rec print"><h3>${esc(r.transaction_id)}</h3>
    <div class="meta">${title(r.industry)}, ${words(r.transaction_type)}<br>${new Date(r.timestamp).toLocaleString("en-GB", {dateStyle: "medium", timeStyle: "short"})}<br>${words(r.channel)}, ${words(r.team)}</div>
    <dl>${r.cost_lines.map(l => `<dt>${title(l.driver)}<small>${esc(l.basis)}</small></dt><dd>${usd(-l.cost)}</dd>`).join("")}
    <dt>${r.value < 0 ? "Penalty" : "Value"}<small>${words(r.outcome)}</small></dt><dd>${usd(r.value)}</dd></dl>
    <dl class="sum"><dt>Net return</dt><dd class="${sign(r.net_return)}">${usd(r.net_return)}</dd><dt>ROI</dt><dd class="${sign(r.net_return)}">${pct(r.roi)}</dd></dl>
    ${stamp(r.outcome)}
    <div class="meta">Because: ${plain(r.rule)}<br>${r.typical != null && r.outcome !== "success" ? `An average success here returns ${usd(r.typical)}<br>` : ""}Config v${esc(r.config_version)}, fingerprint ${esc(r.config_hash)}${r.warnings ? "<br>" + esc(r.warnings) : ""}</div></div>`;
}

/* ---------- replay ---------- */
const rp = {rows: [], i: 0, net: 0, good: 0, pts: [], on: false};
async function replayLoad() {
  rp.on = false; rp.rows = (await api("replay?" + query())).rows; rp.range = [0, 0];
  let n = 0; rp.rows.forEach(r => { n += r.net_return; rp.range[0] = Math.min(rp.range[0], n); rp.range[1] = Math.max(rp.range[1], n); });
  replayReset();
}
function replayReset() { Object.assign(rp, {i: 0, net: 0, good: 0, pts: [0], on: false}); $("#tape").innerHTML = ""; $("#rp-play").textContent = "Play"; $("#rp-play").disabled = !rp.rows.length; replayDraw(); }
function replayDraw() {
  $("#rp-net").textContent = usd(rp.net, 2); $("#rp-net").className = "big " + (rp.i ? sign(rp.net) : "");
  const r = rp.rows[rp.i - 1];
  $("#rp-sub").textContent = r ? `${day(r.timestamp.slice(0, 10))}: ${rp.i.toLocaleString("en-US")} of ${rp.rows.length.toLocaleString("en-US")} transactions, ${pct(rp.good / rp.i)} successful` : rp.rows.length ? `Replays ${rp.rows.length.toLocaleString("en-US")} sample transactions in the order they happened.` : "No transactions match these filters.";
  const W = 700, H = 300, L = 66, {y, ticks} = scale(...(rp.range || [0, 1]), H), n = rp.rows.length || 1;
  const path = rp.pts.map((v, k) => `${k ? "L" : "M"}${(L + Math.min(k * rp.step, rp.i) / n * (W - L)).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  const x = L + rp.i / n * (W - L);
  $("#rp-chart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Running net return">` + ticks.map(v => `<line x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="${v ? "#e3e7f6" : "#1d1b54"}"/><text x="${L - 10}" y="${y(v) + 4}" text-anchor="end">${usd(v, v % 1 ? 1 : 0)}</text>`).join("") +
    `<path d="${path}L${x} ${y(rp.net)}" fill="none" stroke="var(--ink)" stroke-width="2.5" stroke-linejoin="round"/><circle cx="${x}" cy="${y(rp.net)}" r="6" fill="var(--${rp.net < 0 ? "loss" : "gain"})" stroke="#fff" stroke-width="2"/></svg>`;
}
rp.step = 10;
let last = 0, carry = 0;
function tick(now) {
  if (!rp.on) return;
  carry += Math.min(100, now - last) / 1000 * Math.max(8, rp.rows.length / 30) * +$("#rp-speed").value; last = now;   // whole set in about 30 s
  let html = "", n = Math.floor(carry); carry -= n;
  while (n-- > 0 && rp.i < rp.rows.length) {
    const r = rp.rows[rp.i++]; rp.net += r.net_return; rp.good += r.outcome === "success"; if (rp.i % rp.step === 0) rp.pts.push(rp.net);
    html = `<div><span>${esc(r.transaction_id)}</span><span>${words(r.outcome)}</span><span class="${sign(r.net_return)}">${usd(r.net_return)}</span></div>` + html;
  }
  if (html) { const t = $("#tape"); t.insertAdjacentHTML("afterbegin", html); while (t.children.length > 18) t.lastChild.remove(); replayDraw(); }
  if (rp.i >= rp.rows.length) { rp.on = false; $("#rp-play").textContent = "Play again"; return; }
  requestAnimationFrame(tick);
}
$("#rp-play").onclick = () => {
  if (rp.i >= rp.rows.length) replayReset();
  rp.on = !rp.on; $("#rp-play").textContent = rp.on ? "Pause" : "Play"; if (rp.on) { last = performance.now(); requestAnimationFrame(tick); }
};
$("#rp-reset").onclick = replayReset;

/* ---------- what if ---------- */
let cfgs = [], timer, seq = 0;
async function whatifLoad() {
  cfgs = (await api("configs")).configs;
  const s = $("#w-config"), old = s.value;
  s.innerHTML = cfgs.map((c, i) => `<option value="${i}">${title(c.industry)} v${esc(c.version)}</option>`).join("");
  const want = $("#f-industry").value || "chatbot";
  s.value = old && !$("#f-industry").value ? old : cfgs.findLastIndex(c => c.industry === want);
  whatifPick();
}
const rx = o => new RegExp(`(default:\\s*\\{[^}]*\\b${o}:\\s*)(-?[\\d.]+)`);
function whatifPick() {
  const c = cfgs[$("#w-config").value]; $("#w-text").value = c.text;
  const next = cfgs.find(x => x.industry === c.industry && x.from > c.from);
  $("#w-note").textContent = `This version applies to transactions from ${day(c.from)}${next ? ` until v${next.version} starts on ${day(next.from)}` : ""}. Nothing here is saved.`;
  const top = Math.max(...Object.values(c.defaults).filter(v => typeof v === "number").map(Math.abs)) * 2;
  $("#w-sliders").innerHTML = OUT.slice(0, 5).filter(o => rx(o).test(c.text)).map(o => { const v = +c.text.match(rx(o))[2];
    return `<label class="sl"><span>${title(o)}</span><input type="range" data-o="${o}" min="${v < 0 ? -top : 0}" max="${v < 0 ? 0 : top}" step="${top > 40 ? 1 : .5}" value="${v}"><output>${usd(v)}</output></label>`; }).join("");
  $$("#w-sliders input").forEach(i => i.oninput = () => { i.nextElementSibling.textContent = usd(+i.value); $("#w-text").value = $("#w-text").value.replace(rx(i.dataset.o), `$1${i.value}`); compare(); });
  compare();
}
$("#w-text").oninput = () => { $$("#w-sliders input").forEach(i => { const m = $("#w-text").value.match(rx(i.dataset.o)); if (m) { i.value = m[2]; i.nextElementSibling.textContent = usd(+m[2]); } }); compare(); };
$("#w-undo").onclick = whatifPick; $("#w-config").onchange = whatifPick;
function compare() {
  clearTimeout(timer); timer = setTimeout(async () => {
    const c = cfgs[$("#w-config").value], me = ++seq;
    try {
      const d = await api("whatif", {industry: c.industry, text: $("#w-text").value}); if (me !== seq) return;
      const a = d.before, b = d.after, line = (n, k, f) => `<dt>${n}<small>was ${f(a[k])}</small></dt><dd>${f(b[k])}</dd>`, diff = b.net_return - a.net_return;
      $("#w-out").innerHTML = `<div class="rec"><h3>${title(c.industry)}, with your changes</h3><div class="meta">All ${b.transactions} transactions, every version</div>
        <dl>${line("Value earned", "earned", usd)}${line("Penalties", "penalties", usd)}${line("Total cost", "total_cost", v => usd(-v))}</dl>
        <dl class="sum">${line("Net return", "net_return", usd)}${line("ROI", "roi", pct)}</dl>
        <div class="meta">${Math.abs(diff) < .005 ? "Same result as the live config." : `${diff > 0 ? "Better" : "Worse"} by ${usd(Math.abs(diff))}. ${d.moved} transactions changed outcome.`}</div></div>`;
    } catch (e) { if (me === seq) $("#w-out").innerHTML = `<div class="rec"><h3>Config not accepted</h3><div class="meta">${esc(e.message)}</div></div>`; }
  }, 120);
}

/* ---------- add industry ---------- */
async function addIndustry(body) {
  try {
    const d = await api("add", body), t = d.total;
    $("#a-msg").textContent = `${title(d.industry)} is now in every view.`;
    $("#a-out").innerHTML = `<div class="rec print"><h3>${title(d.industry)}</h3><div class="meta">${d.accepted} transactions accepted, ${d.rejected} rejected</div>
      <dl><dt>Value earned</dt><dd>${usd(t.earned, 0)}</dd><dt>Penalties</dt><dd>${usd(t.penalties, 0)}</dd><dt>Infrastructure</dt><dd>${usd(-t.infra_cost, 0)}</dd><dt>Labour</dt><dd>${usd(-t.labour_cost, 0)}</dd></dl>
      <dl class="sum"><dt>Net return</dt><dd class="${sign(t.net_return)}">${usd(t.net_return, 0)}</dd><dt>ROI</dt><dd class="${sign(t.net_return)}">${pct(t.roi)}</dd></dl><div class="meta">Lines of code changed: 0</div></div>`;
    const f = $("#f-industry"); if (![...f.options].some(o => o.value === d.industry)) f.add(new Option(title(d.industry), d.industry));
  } catch (e) { $("#a-msg").textContent = e.message; }
}
$("#a-go").onclick = async () => {
  const y = $("#a-yaml").files[0], c = $("#a-csv").files[0];
  if (!y || !c) return $("#a-msg").textContent = "Choose both files first.";
  addIndustry({config: await y.text(), csv: await c.text()});
};
$("#a-sample").onclick = () => addIndustry({sample: true});
$("#a-reset").onclick = async () => { await api("reset", {}); $("#a-out").innerHTML = ""; $("#a-msg").textContent = "Back to the six starting industries."; $("#f-industry").value = ""; };

/* ---------- shell ---------- */
const load = {overview, chat: () => { if (!$("#c-text").value) { $("#c-text").value = CHATS["Stuck in a loop"]; return chat(); } }, receipts, replay: replayLoad, whatif: whatifLoad, add: () => {}};
async function refresh() {
  $("#tip").hidden = true;
  rp.on = false;
  $$("main>section").forEach(s => s.hidden = s.id !== st.view);
  $$("nav button").forEach(b => b.toggleAttribute("aria-current", b.dataset.view === st.view));
  $("#filters").hidden = ["whatif", "chat"].includes(st.view) || st.view === "add";
  try { await load[st.view](); } catch (e) { alert(e instanceof TypeError ? "Cannot reach the engine. Is the server window still open?" : e.message); }
}
$$("nav button").forEach(b => b.onclick = () => { st.view = b.dataset.view; (hosted ? document.body : window).scrollTo(0, 0); refresh(); });
$$("#filters select,#filters input").forEach(e => e.onchange = async () => {
  if (st.view !== "overview") { const d = await api("overview?" + query()); options($("#f-channel"), d.channels, "All"); options($("#f-team"), d.teams, "All"); }
  refresh(); });
$("#clear").onclick = () => { $$("#filters select,#filters input").forEach(e => e.value = ""); st.by = "industry"; refresh(); };
$$("#by button").forEach(b => b.onclick = () => { st.by = b.dataset.v; overview(); });
$$("#period button").forEach(b => b.onclick = () => { st.period = b.dataset.v; overview(); });
$("#r-outcome").innerHTML = `<option value="">All</option>` + OUT.map(o => `<option value="${o}">${title(o)}</option>`).join(""); $("#r-outcome").value = "looped";
$("#r-outcome").onchange = receipts; $("#r-search").oninput = receipts;
document.addEventListener("mousemove", e => { const t = e.target.closest?.("[data-tip]"), p = $("#tip"); p.hidden = !t; if (t) { p.textContent = t.dataset.tip; p.style.left = Math.min(innerWidth - p.offsetWidth - 8, e.clientX + 14) + "px"; p.style.top = Math.min(innerHeight - p.offsetHeight - 8, e.clientY + 14) + "px"; } });
refresh();
