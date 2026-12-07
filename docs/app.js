const data = await (await fetch("data/site.json", { cache: "no-cache" })).json();
const cats = data.categories;
const cat = Object.fromEntries(cats.map(c => [c.code, c]));
const models = data.models;
const X = data.excerpts;
const gapMap = {};
for (const g of data.gaps) if (g.verification === "confirmed gap") gapMap[`${g.model}|${g.subdomain}`] = g;
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const month = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", { month: "short", year: "numeric" });
const longDate = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const DOMAIN = {
  "Discrimination & Toxicity": "Discrimination and toxicity", "Privacy & Security": "Privacy and security",
  "Misinformation": "Misinformation", "Malicious Actors & Misuse": "Malicious actors and misuse",
  "Human-Computer Interaction": "Human-computer interaction", "Socioeconomic & Environmental": "Socioeconomic and environmental",
  "AI System Safety, Failures & Limitations": "AI system safety, failures and limitations",
};

document.querySelectorAll("[data-stat]").forEach(el => {
  el.textContent = data.corpus[el.dataset.stat].toLocaleString("en-US");
});

// ---------- shared quote renderer ----------
// brief = the report is already named above the quote, so the footer only needs the page link
function quote(e, brief) {
  const tags = (e.evidence === "checkable result" ? '<span class="tag">reports a measured result</span>' : "");
  const t = /^[a-z]/.test(e.text) ? "..." + e.text : e.text;
  const page = `<a href="${esc(e.url)}" target="_blank" rel="noopener">${brief ? "Page" : "page"} ${e.page}</a>`;
  return `<blockquote><p>“${esc(t)}”</p><footer>${brief ? page : `${esc(e.doc)}, ${page}`}${tags}</footer></blockquote>`;
}

// ---------- coverage grid: one row per risk, one column per report ----------
const level = n => (n === 0 ? 0 : n === 1 ? 1 : n < 6 ? 2 : n < 15 ? 3 : 4);
const cellOf = (m, code) => data.cells[`${m.model}|${code}`];
const domains = [];
for (const c of cats) {
  const last = domains[domains.length - 1];
  if (last && last.name === c.domain) last.cats.push(c);
  else domains.push({ name: c.domain, cats: [c] });
}
const devs = [];
models.forEach((m, i) => {
  m.i = i;
  const last = devs[devs.length - 1];
  if (last && last.name === m.developer) last.models.push(m);
  else devs.push({ name: m.developer, models: [m] });
});
// a narrow empty column separates one company's reports from the next
const NCOLS = 1 + models.length + devs.length - 1;
const perDev = fn => devs.map((d, k) => (k ? '<td class="sp"></td>' : "") + d.models.map(fn).join("")).join("");
const twoLine = name => { const k = name.indexOf(" "); return k < 0 ? esc(name) : `${esc(name.slice(0, k))}<br>${esc(name.slice(k + 1))}`; };

const table = document.getElementById("cov");
let html = '<colgroup><col class="risk">' +
  devs.map((d, k) => (k ? '<col class="sp">' : "") + d.models.map(() => '<col class="c">').join("")).join("") + "</colgroup>";
html += '<thead><tr class="devs"><th class="corner"></th>' +
  devs.map((d, k) => (k ? '<th class="sp"></th>' : "") +
    `<th class="dev" colspan="${d.models.length}" scope="colgroup">${esc(d.name)}${d.models.every(m => m.open_weights) ? "<small>open weights</small>" : ""}</th>`).join("") +
  '</tr><tr class="mods"><th class="corner"></th>' +
  devs.map((d, k) => (k ? '<th class="sp"></th>' : "") + d.models.map(m =>
    `<th class="model" scope="col" data-mi="${m.i}"><a href="${esc(m.reports[0].url)}" target="_blank" rel="noopener" title="Open the report: ${esc(m.reports[0].title)}">${twoLine(m.model)}</a><small>${month(m.report_date)}</small></th>`).join("")).join("") +
  "</tr></thead><tbody>";
for (const d of domains) {
  html += `<tr class="dom"><th colspan="${NCOLS}" scope="rowgroup">${DOMAIN[d.name] || esc(d.name)}</th></tr>`;
  for (const c of d.cats) {
    html += `<tr data-code="${c.code}"><th class="risk" scope="row"><button type="button" class="risk-btn" data-code="${c.code}"><span class="code">${c.code}</span><span>${esc(c.name)}</span></button></th>`;
    html += perDev(m => {
      const n = cellOf(m, c.code)?.n || 0;
      const gap = gapMap[`${m.model}|${c.code}`] ? " gap" : "";
      const label = `${m.model}, ${c.code} ${c.name}: ${n === 0 ? "not found" : plural(n, "passage")}${gap ? ", most other reports cover it" : ""}`;
      return `<td><button type="button" class="cell${gap}" data-l="${level(n)}" data-mi="${m.i}" data-code="${c.code}" aria-pressed="false" aria-label="${esc(label)}"></button></td>`;
    });
    html += "</tr>";
  }
}
html += `</tbody><tfoot><tr><th scope="row">Risks covered, out of 24</th>${perDev(m => `<td>${m.covered}</td>`)}</tr></tfoot>`;
table.innerHTML = html;

// the detail drawer opens as a full-width row right under the risk that was clicked
const drawerRow = document.createElement("tr");
drawerRow.className = "drawer-row";
drawerRow.innerHTML = `<td colspan="${NCOLS}"><div class="drawer" aria-live="polite"></div></td>`;
const drawer = drawerRow.firstChild.firstChild;
let openState = null;

function bestModel(code) {
  let best = 0, n = 0;
  for (const m of models) { const c = cellOf(m, code); if (c && c.n > n) { n = c.n; best = m.i; } }
  return best;
}

// "what each lab says" block: one short summary per company or evaluator, every sentence linked to its pages
const devOrder = Object.fromEntries(devs.map((d, k) => [d.name, k]));
const cites = cs => `<span class="cites">(${cs.map(c => `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.model)}, p. ${c.page}</a>`).join(", ")})</span>`;
function saysHTML(code) {
  const list = (data.summaries?.[code] || []).slice().sort((a, b) =>
    (a.kind === "evaluator") - (b.kind === "evaluator") || (devOrder[a.group] ?? 99) - (devOrder[b.group] ?? 99));
  if (!list.length) return "";
  return `<div class="d-says"><h4>What the reports say, in brief</h4><div class="says">` +
    list.map(u => `<div class="say"><h5>${esc(u.group)}${u.kind === "evaluator" ? '<span class="tag ev">independent evaluator</span>' : ""}</h5>` +
      `<p>${u.sentences.map(x => `${esc(x.text)} ${cites(x.cites)}`).join(" ")}</p></div>`).join("") +
    `</div><p class="d-foot">These summaries were written by an AI model from the passages we labeled with this risk, then checked against those passages. Follow the page links to check a claim.</p></div>`;
}
let LINKS = null;
const linkItem = l => `<li><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.title)}</a><span class="pub">${esc(l.publisher)}</span><p>${esc(l.blurb)}</p></li>`;
function moreHTML(code) {
  const list = LINKS?.by_domain?.[code.split(".")[0]];
  if (!list?.length) return "";
  return `<div class="d-more"><h4>Read more about this kind of risk</h4><ul class="links">${list.slice(0, 3).map(linkItem).join("")}</ul></div>`;
}

function drawerHTML(code, mi) {
  const c = cat[code], m = models[mi], cell = cellOf(m, code);
  const covering = models.filter(x => cellOf(x, code)).length;
  const evs = (data.browse[code] || []).map(i => X[i]).filter(e => e.kind === "evaluator");
  const links = m.reports.map(r => `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>`).join(" and ");
  let h = `<div class="d-head"><div><h3><span class="code">${code}</span> ${esc(c.name)}</h3><p class="def">${esc(c.definition)}</p></div>` +
    `<button type="button" class="d-close">Close</button></div>`;
  h += saysHTML(code);
  h += `<div class="d-report"><h4>${esc(m.model)}<small>${esc(m.developer)}, ${month(m.report_date)}</small></h4>`;
  if (!cell) {
    h += gapMap[`${m.model}|${code}`]
      ? `<p class="gapnote">Nothing about this risk was found in this report, even after a second keyword and similarity search. Most other reports in the grid do cover it.</p>`
      : `<p class="meta">No passage in this report was labeled with this risk.</p>`;
  } else {
    h += `<p class="meta">${cell.n === 1 ? "1 passage about this risk:" : cell.n <= cell.ids.length ? `${cell.n} passages about this risk:` : `${cell.n} passages about this risk. The ${cell.ids.length} most relevant:`}</p>` +
      `<div class="qcols">${cell.ids.map(i => quote(X[i], true)).join("")}</div>`;
  }
  h += `<p class="d-foot">Source: ${links}. ${covering} of the ${models.length} company reports mention this risk. Pick another square in this row to compare.</p></div>`;
  if (evs.length) {
    h += `<div class="d-evals"><h4>Independent evaluators on this risk</h4><div class="qcols">` +
      evs.map(e => `<div><p class="who"><strong>${esc(e.source)}</strong> on ${esc(e.model)}</p>${quote(e)}</div>`).join("") + "</div></div>";
  }
  return h + moreHTML(code);
}

function showCell(code, mi, reveal) {
  const tr = table.querySelector(`tr[data-code="${code}"]`);
  const before = tr.getBoundingClientRect().top;
  closeDrawer(true);
  tr.classList.add("open");
  tr.querySelector(`.cell[data-mi="${mi}"]`).setAttribute("aria-pressed", "true");
  table.querySelector(`th.model[data-mi="${mi}"]`).classList.add("on");
  drawer.innerHTML = drawerHTML(code, mi);
  tr.after(drawerRow);
  openState = { code, mi };
  // keep the clicked row where it was on screen, then bring the drawer into view if it is cut off
  window.scrollBy(0, tr.getBoundingClientRect().top - before);
  const head = table.tHead.getBoundingClientRect().height;
  const r = drawerRow.getBoundingClientRect(), top = tr.getBoundingClientRect().top;
  if (reveal) window.scrollBy({ top: top - head - 12, behavior: "smooth" });
  else if (r.bottom > innerHeight) window.scrollBy({ top: Math.min(r.bottom - innerHeight + 16, top - head - 12), behavior: "smooth" });
}

function closeDrawer(keep) {
  table.querySelectorAll('.cell[aria-pressed="true"]').forEach(b => b.setAttribute("aria-pressed", "false"));
  table.querySelectorAll("tr.open").forEach(r => r.classList.remove("open"));
  table.querySelectorAll("th.model.on").forEach(t => t.classList.remove("on"));
  if (!keep) { drawerRow.remove(); openState = null; }
}

table.addEventListener("click", ev => {
  if (ev.target.closest(".d-close")) { closeDrawer(); return; }
  const b = ev.target.closest(".cell");
  if (b) {
    if (openState && openState.code === b.dataset.code && openState.mi === +b.dataset.mi) closeDrawer();
    else showCell(b.dataset.code, +b.dataset.mi);
    return;
  }
  const r = ev.target.closest(".risk-btn");
  if (r) {
    if (openState && openState.code === r.dataset.code) closeDrawer();
    else showCell(r.dataset.code, bestModel(r.dataset.code));
  }
});
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && openState) closeDrawer(); });

// hover: a small label for the square, and its column heading lights up
const tip = document.getElementById("tip");
function showTip(b) {
  const m = models[+b.dataset.mi], n = cellOf(m, b.dataset.code)?.n || 0;
  const gap = b.classList.contains("gap");
  tip.innerHTML = `<strong>${esc(m.model)}</strong>${n ? plural(n, "passage") + " on this risk" : gap ? "Not found. Most other reports cover it" : "Not found in this report"}`;
  tip.hidden = false;
  const r = b.getBoundingClientRect();
  tip.style.left = `${r.left + r.width / 2 + scrollX}px`;
  tip.style.top = `${r.top + scrollY}px`;
  table.querySelectorAll("th.model.hl").forEach(t => t.classList.remove("hl"));
  table.querySelector(`th.model[data-mi="${b.dataset.mi}"]`).classList.add("hl");
}
function hideTip() {
  tip.hidden = true;
  table.querySelectorAll("th.model.hl").forEach(t => t.classList.remove("hl"));
}
table.addEventListener("mouseover", ev => { const b = ev.target.closest(".cell"); if (b) showTip(b); else hideTip(); });
table.addEventListener("mouseleave", hideTip);
table.addEventListener("focusin", ev => { const b = ev.target.closest(".cell"); if (b) showTip(b); else hideTip(); });
table.addEventListener("focusout", hideTip);

// ---------- search: every passage of every report, ranked in the browser ----------
// search.js holds the index and the ranking (meaning plus a small bonus for matching words).
const status = document.getElementById("status"), results = document.getElementById("ask-results");
const input = document.getElementById("q");
let embedder = null, loading = null, searchMod = null;
const getSearch = () => (searchMod ||= import("./search.js"));

async function getEmbedder() {
  if (embedder) return embedder;
  if (!loading) {
    status.textContent = "Loading the search model (about 23 MB, first search only)...";
    loading = import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.0.2")
      .then(t => t.pipeline("feature-extraction", "Xenova/all-MiniLM-L6-v2"))
      .then(p => (embedder = p));
  }
  return loading;
}

const PER_SOURCE = 3, PER_DOC = 2;
function hitHTML(e) {
  const t = /^[a-z]/.test(e.text) ? "..." + e.text : e.text;
  const label = e.kind === "lab" ? e.model : e.doc;
  return `<blockquote><p>“${esc(t)}”</p><footer><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(label)}, page ${e.page}</a>` +
    (e.evidence === "checkable result" ? '<span class="tag">reports a measured result</span>' : "") + "</footer></blockquote>";
}

async function runSearch(text) {
  text = text.trim();
  if (!text) { status.textContent = "Type a topic or a question first, or pick one of the examples."; return; }
  input.value = text;
  results.innerHTML = "";
  let S, info, ranked, semantic = true;
  try { S = await getSearch(); info = await S.loadIndex(); }
  catch (err) { status.textContent = "The search data couldn't load. Check your connection and try again."; return; }
  try {
    const emb = await getEmbedder();
    status.textContent = "Searching...";
    const q = (await emb(text, { pooling: "mean", normalize: true })).data;
    // keep every passage above the cutoff that the evaluation found (see pipeline/outputs/search_eval.md)
    ranked = S.rank(q, text, Infinity).filter(h => h.score >= S.CUTOFF);
  } catch (err) {
    // no embedding model (offline?): fall back to plain word matching on the excerpts
    semantic = false;
    const words = [...new Set(text.toLowerCase().match(/[a-z0-9]{3,}/g) || [])];
    ranked = [];
    for (let i = 0; i < info.count; i++) {
      const t = S.passage(i).text.toLowerCase(), n = words.filter(w => t.includes(w)).length;
      if (n) ranked.push({ i, score: n / words.length });
    }
    ranked = ranked.sort((a, b) => b.score - a.score).slice(0, 60);
  }
  // group by who published the report: up to 3 passages each, at most 2 from one document,
  // and nothing much weaker than that publisher's best passage
  const strong = semantic ? S.STRONG : 0, groups = new Map(), perDoc = {};
  for (const h of ranked) {
    const e = S.passage(h.i);
    if (!groups.has(e.source)) groups.set(e.source, { source: e.source, kind: e.kind, hits: [], best: h.score, strongDocs: new Set() });
    const g = groups.get(e.source);
    if (h.score >= strong) g.strongDocs.add(e.docIndex);
    if (g.hits.length >= PER_SOURCE || (perDoc[e.docIndex] || 0) >= PER_DOC || h.score < g.best - 0.12) continue;
    g.hits.push(e); perDoc[e.docIndex] = (perDoc[e.docIndex] || 0) + 1;
  }
  const votes = {};
  ranked.slice(0, 25).forEach(h => { const c = S.passage(h.i).code; if (c) votes[c] = (votes[c] || 0) + h.score; });
  const topCats = Object.entries(votes).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([c]) => c);

  const block = (kind, title, noun) => {
    const gs = [...groups.values()].filter(g => g.kind === kind);
    const allSources = [...new Set(info.docs.filter(d => d.kind === kind).map(d => d.source))];
    const missing = allSources.filter(s => !groups.has(s));
    let h = `<div class="res-kind"><h3 class="sub">${title}</h3>`;
    h += gs.map(g => `<div class="src"><h4>${esc(g.source)}${g.best < strong ? '<small>related, not a direct match</small>' : ""}</h4><div class="qcols">${g.hits.map(hitHTML).join("")}</div></div>`).join("");
    if (!gs.length) h += `<p class="meta">No close match in any ${noun} report.</p>`;
    else if (missing.length) h += `<p class="meta">No close match found in the reports from ${missing.map(esc).join(", ")}. A report can use other words for the same topic, so also check the grid above.</p>`;
    return h + "</div>";
  };
  const nDocs = kind => [...groups.values()].filter(g => g.kind === kind).reduce((n, g) => n + g.strongDocs.size, 0);
  const total = kind => info.docs.filter(d => d.kind === kind).length;
  if (!groups.size) {
    status.textContent = `No passage in the ${info.docs.length} reports is close to "${text}". Try other words.`;
    return;
  }
  status.textContent = semantic
    ? `"${text}": strong matches in ${nDocs("lab")} of ${total("lab")} company reports and ${nDocs("evaluator")} of ${total("evaluator")} evaluator reports.`
    : "The search model couldn't load (no internet?), so these are keyword matches instead.";
  const catChips = topCats.length
    ? `<div class="cats">Closest risk categories: ${topCats.map(c => `<button type="button" class="chip cat" data-cat="${c}">${c} ${esc(cat[c].name)}</button>`).join("")}</div>`
    : "";
  results.innerHTML = catChips + block("lab", "What the companies report", "company") + block("evaluator", "What independent evaluators report", "evaluator");
}

document.getElementById("ask-form").addEventListener("submit", ev => { ev.preventDefault(); runSearch(input.value); });
results.addEventListener("click", ev => {
  const c = ev.target.closest("[data-cat]");
  if (c) showCell(c.dataset.cat, bestModel(c.dataset.cat), true);
});
const EXAMPLES = ["Can the model help someone make a biological weapon?", "evaluation awareness", "sandbagging",
  "Can the model be tricked by prompt injection?", "sycophancy", "child safety"];
document.getElementById("examples").innerHTML = EXAMPLES.map(t => `<button class="chip" type="button">${esc(t)}</button>`).join("");
document.getElementById("examples").addEventListener("click", ev => { const b = ev.target.closest(".chip"); if (b) runSearch(b.textContent); });
input.addEventListener("focus", () => { getSearch().then(S => S.loadIndex()).catch(() => {}); getEmbedder().catch(() => {}); }, { once: true });

// ---------- findings ----------
const closed = models.filter(m => !m.open_weights), open = models.filter(m => m.open_weights);
const avg = a => (a.reduce((s, m) => s + m.covered, 0) / a.length).toFixed(1);
const fused = data.labeler_eval.find(r => r.labeler.startsWith("Fused"));
const bestSingle = Math.max(...data.labeler_eval.filter(r => r.labeler.startsWith("L")).map(r => r.macro_f1));
const confirmed = data.gaps.filter(g => g.verification === "confirmed gap").length;
const maxCheck = Math.round(Math.max(...models.map(m => m.checkable_share)) * 100);
// a short report and a long report from the same company, to show how much length matters
const byName = Object.fromEntries(models.map(m => [m.model, m]));
const pagesOf = m => m.reports.reduce((n, r) => n + (r.pages || 0), 0);
const shortM = byName["Gemini 3 Pro"], longM = byName["Gemini 4 Argon"];
const lengthFinding = shortM && longM ? `<p><strong>Longer reports cover more risks.</strong> Google's Gemini 3 Pro documents total ${pagesOf(shortM)} pages and cover ${shortM.covered} categories. Its Gemini 4 Argon documents total ${pagesOf(longM)} pages and cover ${longM.covered}. A sparse column often reflects a short document.</p>` : "";
document.getElementById("findings").innerHTML = `
  ${lengthFinding}
  <p><strong>Reports for closed models cover about twice as many risks.</strong> Closed-weight models' reports cover ${avg(closed)} of the 24 categories on average. The ${open.length} open-weight Kimi reports cover ${avg(open)}.</p>
  <p><strong>Reports haven't clearly broadened over time.</strong> Newer and more capable models don't have reports that cover more categories. With ${models.length} models, this is weak evidence either way.</p>
  <p><strong>Few passages report measured results.</strong> Most risk passages describe what was done or state a conclusion. At most ${maxCheck}% in any report give numbers along with a method.</p>
  <p><strong>Apparent gaps need a second look.</strong> ${data.gaps.length} times, a report seemed to skip a risk most others cover. A second search confirmed ${confirmed}. The rest were labeling misses, so the grid marks only confirmed gaps.</p>
  <p><strong>Combining sources and methods pays off.</strong> On MIT's labeled examples, the combined labeler scores ${fused.macro_f1.toFixed(2)} macro-F1, above the best single method at ${bestSingle.toFixed(2)}. Keyword search over the reports alone can't answer anything about dates, capability or open models; that needs the link to Epoch.</p>`;

const lve = data.lab_vs_evaluator.filter(r => r.risk_domain.startsWith("AI System"));
const bar = (cls, share, label) => `<div class="bar ${cls}"><div class="track"><div class="fill" style="width:${share * 100}%"></div></div><span>${label}, ${Math.round(share * 100)}%</span></div>`;
document.getElementById("lve").innerHTML = lve.map(r =>
  `<div class="bar-row"><span class="m">${esc(r.model)}</span>${bar("lab", r.lab_share, "Company report")}${bar("eval", r.evaluator_share, "Independent evaluator")}</div>`).join("");

// ---------- the reports we read ----------
document.getElementById("docs").innerHTML = `<thead><tr><th scope="col">Report</th><th scope="col">Published by</th><th scope="col">Model</th><th scope="col">Date</th><th scope="col">Length</th></tr></thead><tbody>` +
  data.documents.map(d => `<tr><td><a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.title)}</a></td>` +
    `<td>${esc(d.source)}${d.kind === "evaluator" ? ", independent evaluator" : ""}</td><td>${esc(d.model)}</td><td>${month(d.date)}</td>` +
    `<td>${d.pages ? d.pages + " pages" : "Web page"}</td></tr>`).join("") + "</tbody>";

// ---------- further reading (links checked by hand, kept in data/links.json) ----------
const acc = (title, body, count) => `<details class="acc"><summary>${title}${count ? `<span class="n">${count}</span>` : ""}</summary><div class="acc-body">${body}</div></details>`;
fetch("data/links.json", { cache: "no-cache" }).then(r => (r.ok ? r.json() : null)).then(L => {
  if (!L) return;
  LINKS = L;
  const byDomain = domains.map((d, k) => {
    const list = L.by_domain?.[String(k + 1)] || [];
    return list.length ? acc(DOMAIN[d.name] || esc(d.name), `<ul class="links cols">${list.map(linkItem).join("")}</ul>`, list.length) : "";
  }).join("");
  // newer file shape: publishers grouped by kind, each with its own outlets
  const pubs = (L.publishers || []).map(g => acc(esc(g.group),
    g.items.map(it => `<div class="pubrow"><h4>${esc(it.publisher)}</h4><ul class="links plain">` +
      it.links.map(l => `<li><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.title)}</a><p>${esc(l.blurb)}</p></li>`).join("") + "</ul></div>").join(""),
    g.items.reduce((n, it) => n + it.links.length, 0))).join("");
  const hubs = !pubs && L.hubs?.length ? acc("All sources", `<ul class="links cols">${L.hubs.map(linkItem).join("")}</ul>`, L.hubs.length) : "";
  const start = L.getting_started || [];
  document.getElementById("links").innerHTML =
    `<h3 class="sub">By kind of risk</h3>${byDomain}` +
    `<h3 class="sub">Where the research is published</h3>${pubs}${hubs}` +
    `<h3 class="sub">New to AI safety</h3>${acc("Courses, guides and programs", `<ul class="links cols">${start.map(linkItem).join("")}</ul>`, start.length)}` +
    `<p class="note">Links checked on ${longDate(L.checked_on)}.</p>`;
  document.getElementById("more").hidden = false;
  document.querySelector('.jump a[href="#more"]').hidden = false;
}).catch(() => {});

// ---------- incidents (each one checked against its sources, kept in data/incidents.json) ----------
fetch("data/incidents.json", { cache: "no-cache" }).then(r => (r.ok ? r.json() : null)).then(I => {
  if (!I?.incidents?.length) return;
  const list = I.incidents, box = document.getElementById("inc-list"), filters = document.getElementById("inc-filters");
  const labs = [...new Set(list.flatMap(x => x.labs))].sort();
  const when = d => new Date((d.length === 7 ? d + "-15" : d) + "T12:00:00").toLocaleDateString("en-US", d.length === 7 ? { month: "short", year: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
  const KIND = { misuse: "Misuse", security: "Security", "model behaviour": "Model behaviour", legal: "Legal" };
  let lab = "All";
  const draw = () => {
    filters.innerHTML = ["All", ...labs].map(l => `<button type="button" class="chip${l === lab ? " on" : ""}" data-lab="${esc(l)}">${esc(l)}</button>`).join("");
    const shown = list.filter(x => lab === "All" || x.labs.includes(lab));
    box.innerHTML = shown.map(x => `<details class="acc inc"><summary><span class="when">${when(x.date)}</span><span class="what">${esc(x.title)}</span>` +
      `<span class="tags">${x.labs.map(l => `<span class="tag">${esc(l)}</span>`).join("")}<span class="tag kind">${esc(KIND[x.kind] || x.kind)}</span></span></summary>` +
      `<div class="acc-body"><p>${esc(x.summary)}</p><p class="srcs">Sources: ${x.sources.map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.publisher)}</a>`).join(", ")}` +
      `${x.confidence === "news reports only" ? " (news reports only, no primary source)" : ""}. ` +
      (x.risk_domain && domains[x.risk_domain - 1] ? `Related risk area: ${DOMAIN[domains[x.risk_domain - 1].name]}.` : "") + "</p></div></details>").join("");
  };
  filters.addEventListener("click", ev => { const b = ev.target.closest("[data-lab]"); if (b) { lab = b.dataset.lab; draw(); } });
  draw();
  document.getElementById("inc-note").textContent = `${list.length} incidents, checked against their sources on ${longDate(I.checked_on)}.`;
  document.getElementById("incidents").hidden = false;
  document.querySelector('.jump a[href="#incidents"]').hidden = false;
}).catch(() => {});

if (data.updated) document.getElementById("updated").textContent = `Last updated ${longDate(data.updated)}.`;
