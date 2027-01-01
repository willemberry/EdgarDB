type Company = { ticker: string, name: string, cik: number, industry: string | null }
type Filing = Company & { id: string, form: string, report: string, filed: string, url: string, sample: number }
type Hit = Filing & { passage_id: number, section: string, excerpt: string, score: number }
type Page<T> = { items: T[], limit: number, offset: number, total: number, retrieval?: { approximate: boolean, candidates: number, candidate_limit: number, scope?: string, indexed?: number, eligible?: number } }
type Row = { end: string, currency: string, values: Record<string, number | null>, sources: Record<string, { url: string, concept: string, filed: string, value: string }[]> }
type Sheet = { items: Row[], fields: string[], ratios: string[] }
type Change = { kind: string, before: [string, boolean][], after: [string, boolean][] }
type Diff = { before: Filing, after: Filing, changes: Record<string, Change[]>, financials: [Row | null, Row | null] }
type Params = Record<string, string>
const main = document.querySelector("main")!
const theme = document.querySelector<HTMLButtonElement>("#theme")!
const escapeHtml = (s: unknown) => String(s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;")
const e = escapeHtml
const qs = (p: Params) => new URLSearchParams(Object.entries(p).filter(([, v]) => v)).toString()
const url = (page: string, p: Params = {}) => "#" + page + "?" + qs(p)
const base = "/api/v1/"
const choose = (list: string[], selected: string) => list.map(x => `<option ${selected === x ? "selected" : ""} value="${e(x)}">${e(x || "All forms")}</option>`).join("")
const label = (s: string) => s.replaceAll("_", " ").replace(/^./, x => x.toUpperCase()).replace("Eps", "Diluted EPS").replace("Roe", "ROE").replace("Fcf", "FCF")
const title = (small: string, big: string) => `<div class="eyebrow">${e(small)}</div><h1>${e(big)}</h1>`
const empty = (s = "No matches. Try another filter.") => `<p class="notice">${e(s)}</p>`
function secLink(raw: string, label: string) {
  try {
    const u = new URL(raw)
    if (u.protocol === "https:" && ["www.sec.gov", "data.sec.gov"].includes(u.host) && !u.username && !u.password)
      return `<a href="${e(u.href)}" target="_blank" rel="noopener noreferrer">${e(label)}</a>`
  } catch {}
  return e(label) + " (source unavailable)"
}
const source = (f: Filing) => secLink(f.url,"Original SEC filing ↗")
const profile = (s: string) => `<a class="ticker" href="${url("company", { ticker: s })}">${e(s)}</a>`
const sample = (flag: number) => flag ? empty("Selected excerpts and transcribed figures only. Open the SEC filing for the full disclosure.") : ""
let generation = 0
async function get<T>(path: string, p: Params = {}): Promise<T> {
  const res = await fetch(base + path + "?" + qs(p))
  const data = await res.json()
  if (!res.ok) throw new Error(data.error || "Could not load data")
  return data as T
}
function mark(text: string, q: string, exact = false) {
  const tokens = exact ? [q] : q.match(/[\p{L}\p{N}]+/gu)
  if (!tokens?.length || !q) return e(text)
  const pattern = tokens.map(t => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")
  return text.split(new RegExp("(" + pattern + ")", "ig")).map((t, i) => i % 2 ? `<mark>${e(t)}</mark>` : e(t)).join("")
}
function pager<T>(page: string, p: Params, d: Page<T>) {
  const link = (n: number, t: string) => `<a href="${url(page, { ...p, offset: String(n) })}">${t}</a>`
  return `<div class="row">${d.offset ? link(Math.max(0, d.offset - d.limit), "← Previous") : ""}<small>${d.total ? d.offset + 1 : 0}–${d.offset + d.items.length} of ${d.total}</small>${d.offset + d.limit < d.total ? link(d.offset + d.limit, "Next →") : ""}</div>`
}
function grid(headers: string[], rows: string[][]) {
  return `<div class="scroll"><table><thead><tr>${headers.map(h => `<th>${e(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => "<tr>" + r.map(v => `<td>${v}</td>`).join("") + "</tr>").join("")}</tbody></table></div>`
}
function filings(rows: Filing[]) {
  return rows.length ? grid(["Issuer", "Company", "Form", "Period end", "Filed", "Document"], rows.map(f => [profile(f.ticker), e(f.name), e(f.form), e(f.report), e(f.filed), `<a href="${url("filing", { id: f.id })}">${f.sample ? "Excerpt" : "Read"} →</a>`])) : empty("No local filings. Run edgardb demo or ingest a ticker.")
}
const bar = (q = "") => `<div class="bar"><input name="q" aria-label="Search filings" placeholder='Search filing text or a phrase…' value="${e(q)}" maxlength="256"><button class="primary">Search ↗</button></div>`
const examples = ["artificial intelligence", '"supply chain"', "interest rate", "capital expenditures"]
async function home(p: Params) {
  const [stats, page] = await Promise.all([get<Record<string, number>>("health"), get<Page<Filing>>("filings", { limit: "12", offset: p.offset })])
  return title("Research workspace", "Search SEC filings") + (stats.samples ? empty("This index includes " + stats.samples + " sample filings with selected excerpts. Counts and results reflect local data only.") : "") + `<form data-page="search">${bar()}</form><div class="tags">${examples.map(q => `<a href="${url("search", { q })}">${e(q)}</a>`).join("")}</div>
  <section class="stats">${["companies", "filings", "passages", "observations"].map(k => `<div>${label(k)}<strong>${stats[k].toLocaleString()}</strong></div>`).join("")}</section>
  <div class="row"><h2>Recently indexed</h2><small>${stats.samples ? stats.samples + " sample filings" : "Local index"}</small></div>${filings(page.items)}${pager("home", p, page)}`
}
const retrievalModes = [
  ["lexical", "BM25 · all terms / phrases"],
  ["ranked", "BM25 · ranked (recommended)"],
  ["semantic", "Local SVD · experimental"],
  ["hybrid", "SVD fusion · experimental"],
  ["vector", "Feature-hash cosine · experimental"],
  ["fusion", "Independent rank fusion · experimental"],
]
const input = (p: Params, k: string, t: string, type = "text") => `<label>${t}<input type="${type}" name="${k}" value="${e(p[k])}"></label>`
async function results(p: Params) {
  const forms = ["", "10-K", "10-Q", "8-K", "20-F", "6-K", "S-1", "DEF 14A", "13F-HR"]
  const fields = title("Discovery", "Filing search") + `<form data-page="search">${bar(p.q)}<div class="filters">${input(p, "ticker", "Ticker")}${input(p, "company", "Company")}<label>Form<select name="form">${choose([...forms, ...forms.slice(1).map(f => f + "/A")], p.form)}</select></label>${input(p, "section", "Section")}${input(p, "start", "Filed from", "date")}${input(p, "end", "Through", "date")}<label>Retrieval<select name="mode">${retrievalModes.map(([value,label])=>`<option value="${value}" ${(p.mode||"lexical")===value?"selected":""}>${e(label)}</option>`).join("")}</select></label></div></form><p>Use quotes for an exact phrase in lexical mode. Press / to search, then J or K to move between results.</p>`
  if (!p.q) return fields
  const started = performance.now()
  try {
    const [matches, data] = await Promise.all([get<Page<Company>>("companies", { q: p.q, limit: "5" }), get<Page<Hit>>("search", p)])
    const explanation = p.mode === "ranked" ? "BM25 ranks passages matching any query term. Rare terms and document length affect rank." :
      (!p.mode || p.mode === "lexical") ? "All terms must match. Quoted words must appear together in one passage." :
      data.retrieval?.approximate ? "Ranking uses a limited candidate set. Totals cover candidates only." : "Scores reflect similarity within the eligible index."
    return fields + `<details><summary>How results are ranked · ${Math.round(performance.now()-started)} ms including network</summary><p>${explanation}</p></details>` + matches.items.map(c => `<p>${profile(c.ticker)} · ${e(c.name)}</p>`).join("") + `<h2>${data.total} ${data.retrieval?.scope === "persistent_vectors" ? "positive vector matches" : data.retrieval?.approximate ? "ranked candidate passages" : "matching passages"}</h2>${data.retrieval?.scope === "persistent_vectors" ? `<p class="muted">Persistent feature-hash vectors: ${e(data.retrieval.indexed)} of ${e(data.retrieval.eligible)} eligible passages indexed.${data.retrieval.approximate ? " Partial index; run vector-sync." : ""}</p>` : data.retrieval?.approximate ? `<p class="muted">Approximate retrieval: ranked ${e(data.retrieval.candidates)} candidates (limit ${e(data.retrieval.candidate_limit)}). This is not an exhaustive corpus count.</p>` : ""}` + (data.total ? "" : empty("No passages found. Try fewer filters or a shorter phrase.")) + data.items.map(f => `<article>${profile(f.ticker)} · ${e(f.form)} · ${e(f.filed)} ${f.sample ? "· Sample" : ""}
      <h3><a class="hit" href="${url("filing", { id: f.id, focus: String(f.passage_id) })}">${e(f.section)} ↗</a></h3>${mark(f.excerpt, p.q)}</article>`).join("") + pager("search", p, data)
  } catch (err) { return fields + empty(String(err)) }
}
function number(v: number | null | undefined, k: string) {
  if (v == null) return "—"
  const pct = k.endsWith("margin") || k === "roe" || k === "revenue_growth"
  const ratio = k === "debt_to_equity"
  return (pct ? v * 100 : ratio || k === "eps" ? v : v / 1e6).toLocaleString("en-US", { maximumFractionDigits: 2 }) + (pct ? "%" : ratio ? "×" : "")
}
function cell(r: Row, k: string, context?: Params) {
  const v = number(r.values[k], k)
  if (v === "—") return v
  const source = r.sources[k][0]
  const show = context && r.sources[k].length === 1 && source.concept.includes(":") && !source.concept.startsWith("10-K:")
  const query = { ...context, metric: k, end: r.end, unit: k === "eps" ? r.currency + "/shares" : r.currency }
  const history = show ? `<br><a href="${url("revisions", query)}">View revision history</a>` : ""
  return `<details><summary>${v}</summary>${r.sources[k].map(s => secLink(s.url,`${s.concept} · ${s.value} · ${s.filed}`)).join("<br>")}${history}</details>`
}
function chart(rows: Row[], metric: string) {
  const data = rows.slice().reverse().filter(r => r.values[metric] != null)
  if (!data.length) return empty("No observations for this metric.")
  const peak = Math.max(...data.map(r => Math.abs(r.values[metric]!)), 1e-9)
  return data.map(r => `<div class="plot"><span>${e(r.end)}</span><svg viewBox="0 0 500 14" preserveAspectRatio="none" role="img" aria-label="${number(r.values[metric], metric)}"><rect class="${r.values[metric]! < 0 ? "neg" : ""}" height="14" width="${Math.abs(r.values[metric]!) * 500 / peak}"/></svg><b>${number(r.values[metric], metric)}</b></div>`).join("")
}
async function company(p: Params) {
  const path = "companies/" + encodeURIComponent(p.ticker)
  const options = { period: p.period || "annual", years: "10", as_of: p.as_of, currency: p.currency || "USD" }
  const [c, f, d] = await Promise.all([get<Company>(path), get<Page<Filing>>(path + "/filings", { offset: p.offset, end: p.as_of }), get<Sheet>(path + "/financials", options)])
  const keys = d.fields.filter(k => d.items.some(r => r.values[k] != null))
  const metric = keys.includes(p.metric) ? p.metric : keys[0]
  const filters = `<form data-page="company" class="filters"><input type="hidden" name="ticker" value="${e(c.ticker)}"><label>Frequency<select name="period">${choose(["annual", "quarterly"], options.period)}</select></label>${input(options, "as_of", "As of", "date")}${input(options, "currency", "Currency")}<label>Chart<select name="metric">${choose(keys, metric)}</select></label><button>Apply</button></form>`
  return title(c.ticker + "  /  CIK " + c.cik, c.name) + e(c.industry) + sample(f.items.some(r => r.sample) ? 1 : 0) + filters +
    `<div class="row"><h2>Financial history</h2><a href="${base + path}/financials?${qs({ ...options, format: "csv" })}" download="${e(c.ticker)}.csv">Export CSV ↓</a><a href="${base + path}/financials?${qs(options)}" download="${e(c.ticker)}.json">Export JSON ↓</a></div>
  <p>${e(options.currency)} millions except EPS and ratios. Select a value for sources. Bars show magnitude.</p>` +
    (keys.length ? `<h3>${label(metric)}</h3>${chart(d.items, metric)}<div class="numeric">${grid(["Metric", ...d.items.map(r => r.end)], keys.map(k => [label(k), ...d.items.map(r => cell(r, k, { ticker: c.ticker, as_of: p.as_of || "9999-12-31" }))]))}</div>` : empty("No financial data for these settings.")) +
    `<div class="row"><h2>Filing history</h2><a href="${url("compare", { ticker: c.ticker })}">Compare filings →</a></div>` + filings(f.items) + pager("company", p, f)
}
async function reader(p: Params) {
  const path = "filings/" + encodeURIComponent(p.id)
  const [f, d] = await Promise.all([get<Filing>(path), get<{ sections: Record<string, { id: number, text: string }[]> }>(path + "/sections")])
  const sections = Object.entries(d.sections)
  return title(f.ticker + " / " + f.form + " / Filed " + f.filed, f.name) + `<div class="row">${profile(f.ticker)} ${source(f)} <a href="${url("compare", { ticker: f.ticker, b: f.id })}">Compare →</a></div>${sample(f.sample)}
  <form data-page="filing" class="filters"><input name="id" type="hidden" value="${e(f.id)}">${input(p, "find", "Find within filing")}<button>Find</button></form>
  <div class="reader"><aside>${sections.map(([s], i) => `<a href="${url("filing", { id: f.id, focus: String(sections[i][1][0].id) })}">${e(s)}</a>`).join("")}</aside>
  <div>${sections.map(([s, rows]) => {
    const found = rows.filter(r => !p.find || r.text.toLowerCase().includes(p.find.toLowerCase()))
    return found.length ? `<h2>${e(s)}</h2>` + found.map(r => `<p id="p${r.id}">${mark(r.text, p.find, true)}</p>`).join("") : ""
  }).join("") || empty()}</div></div>`
}
async function comparison(p: Params) {
  const ticker = p.ticker || "AAPL"
  let html = title("Disclosure changes", "Compare filings") + `<form class="filters" data-page="compare">${input({ ticker }, "ticker", "Ticker")}<button>Load filings</button></form>`
  try {
    const path = "companies/" + encodeURIComponent(ticker) + "/filings"
    const page = await get<Page<Filing>>(path, { limit: "100" })
    const rows = page.items
    while (rows.length < page.total) {
      const next = await get<Page<Filing>>(path, { limit: "100", offset: String(rows.length) })
      if (!next.items.length) break
      rows.push(...next.items)
    }
    rows.sort((a, b) => b.filed.localeCompare(a.filed))
    const b = rows.find(r => r.id === p.b) || rows[0]
    if (!b) return html + empty("No filings indexed.")
    const a = rows.find(r => r.id === p.a) || rows.find(r => r.id !== b.id && r.form === b.form)
    const select = (k: string, selected?: Filing) => `<label>${k === "a" ? "Earlier" : "Later"}<select name="${k}">${rows.map(r => `<option ${r === selected ? "selected" : ""} value="${e(r.id)}">${e(r.form)} · ${e(r.filed)} · ${e(r.id.slice(-6))}</option>`).join("")}</select></label>`
    html += `<form class="filters" data-page="compare"><input name="ticker" type="hidden" value="${e(ticker)}">${select("a", a)}${select("b", b)}<button class="primary">Compare</button></form>`
    if (!a) return html + empty("Choose two filings in the same form family.")
    const d = await get<Diff>("compare", { a: a.id, b: b.id })
    const [x, y] = d.financials
    const side = (parts: [string, boolean][], tag: string) => parts.map(([s, changed]) => changed ? `<${tag}>${e(s)}</${tag}>` : e(s)).join(" ")
    return html + (a.sample || b.sample ? empty("Sample comparison covers excerpts only. Differences may reflect excerpt selection.") : "") + `<div class="split"><div>${e(a.filed)} · ${source(a)}</div><div>${e(b.filed)} · ${source(b)}</div></div>` +
      (Object.entries(d.changes).filter(([, items]) => items.length).map(([s, items]) => `<h2>${e(s)}</h2>` + items.map(r => `<div class="split"><div>${side(r.before, "del")}</div><div>${side(r.after, "ins")}</div></div>`).join("")).join("") || empty("No wording changes found.")) +
      (x && y ? `<h2>Financial changes</h2><p>USD millions except EPS and ratios. Changes in percentages are percentage points.</p><div class="numeric">${grid(["Metric", x.end, y.end, "Change"], Object.keys(x.values).filter(k => x.values[k] != null || y.values[k] != null).map(k => [label(k), cell(x, k), cell(y, k), number(x.values[k] != null && y.values[k] != null ? y.values[k]! - x.values[k]! : null, k)]))}</div>` : "")
  } catch (err) { return html + empty(String(err)) }
}
async function directory(p: Params) {
  const page = await get<Page<Company>>("companies", p)
  return title("Issuer directory", "Companies") + `<form data-page="companies">${bar(p.q)}</form>` + grid(["Ticker", "Company", "CIK"], page.items.map(r => [profile(r.ticker), e(r.name), String(r.cik)])) + pager("companies", p, page)
}
async function developers(p: Params) {
  const route = p.route || "search?q=artificial+intelligence"
  let output = ""
  if (/^[a-zA-Z0-9?&=%+_\/-]+$/.test(route) && !route.startsWith("/")) {
    const res = await fetch(base + route)
    output = (await res.text()).slice(0, 6000)
    try { output = JSON.stringify(JSON.parse(output), null, 2) } catch { }
  }
  return title("Developer tools", "Explore the API") + `<p>GET /api/v1/ · <a href="/openapi.json">OpenAPI schema ↗</a></p><form class="bar" data-page="developers"><input aria-label="API path" name="route" value="${e(route)}"><button>Run GET</button></form><pre>${e(output) || "Use a relative API route"}</pre><h2>Python SDK &amp; CLI</h2><pre>from edgardb import EdgarDB
db = EdgarDB()
db.company("AAPL").financials(period="annual", years=5)

edgardb ingest AAPL --start 2024-01-01
edgardb compare AAPL 2024 2025</pre><h2>Data methodology</h2><p>Company Facts observations are selected by filing date, report end and currency. Free cash flow subtracts capital spending from operating cash flow. Missing inputs remain unknown. Quarterly cash flows can be differences between cumulative observations.</p><h2>Architecture</h2><p>One ingestion writer updates a SQLite database and FTS5 index. The HTTP API, client and local commands share query logic. Lexical search ranks passages with BM25. Semantic search fits a local latent model on up to 256 candidates; large scopes use FTS5 candidate retrieval before numerical projection. Hybrid search fuses ranks and labels approximate results.</p>`
}
type Revision = { filed: string, accession: string, val: string, concept: string, start: string, changed: boolean, same_day: boolean, amendment: boolean | null, first_seen: string }
async function revisions(p: Params) {
  const path = "companies/" + encodeURIComponent(p.ticker) + "/revisions"
  const params = { metric: p.metric, end: p.end, as_of: p.as_of, unit: p.unit }
  const data = await get<{ items: Revision[], cik: number }>(path, params)
  const heading = title(p.ticker + " · " + p.end, p.metric)
  const cutoff = p.as_of === "9999-12-31" ? "All filing dates" : "Filed through " + e(p.as_of)
  const note = `<p>${e(p.unit)} · ${cutoff}. Highlighted values differ from the preceding entry with the same concept and start date. Same-day order is ambiguous.</p>`
  const rows = data.items.map(r => [e(r.filed), e(r.start || "Instant"), r.changed ? `<mark>${e(r.val)}</mark>` : e(r.val), secLink(`https://www.sec.gov/Archives/edgar/data/${data.cik}/${r.accession.replaceAll("-", "")}/${r.accession}-index.htm`, r.accession) + (r.amendment ? " · amendment" : "") + (r.same_day ? " · same day" : ""), e(r.concept), e(r.first_seen)])
  return heading + note + (rows.length ? grid(["Filed", "Period start", "Value", "Evidence", "Concept", "First seen (UTC)"], rows) : empty("No archived observations for this period."))
}
const views: Record<string, (p: Params) => Promise<string>> = { home, revisions, search: results, company, companies: directory, filing: reader, compare: comparison, developers }
async function render() {
  const ticket = ++generation
  const [page, params] = location.hash.slice(1).split("?")
  const p = Object.fromEntries(new URLSearchParams(params))
  main.setAttribute("aria-busy", "true")
  main.innerHTML = '<p role="status" class="notice">Loading local data…</p>'
  document.querySelectorAll("nav a").forEach(a => a.setAttribute("aria-current", a.getAttribute("href") === "#" + (page || "home") ? "page" : "false"))
  try {
    const html = await (Object.hasOwn(views, page) ? views[page] : home)(p)
    if (ticket !== generation) return
    main.innerHTML = html
    main.focus()
    window.scrollTo(0, 0)
    if (p.focus) document.getElementById("p" + p.focus)?.scrollIntoView({ block: "center" })
  } catch (err) { if (ticket === generation) main.innerHTML = empty(String(err)) }
  finally { if (ticket === generation) main.setAttribute("aria-busy", "false") }
}
main.addEventListener("submit", event => {
  event.preventDefault()
  const form = event.target as HTMLFormElement
  const hash = url(form.dataset.page!, Object.fromEntries(new FormData(form)) as Params)
  if (location.hash === hash) void render()
  else location.hash = hash
})
document.addEventListener("keydown", ev => {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || /INPUT|SELECT|TEXTAREA/.test((ev.target as HTMLElement).tagName)) return
  if (ev.key === "/") { ev.preventDefault(); main.querySelector<HTMLInputElement>("input[name=q]")?.focus() }
  if (ev.key === "j" || ev.key === "k") {
    const hits = Array.from(document.querySelectorAll<HTMLElement>(".hit"))
    const i = hits.indexOf(document.activeElement as HTMLElement)
    hits[Math.max(0, i + (ev.key === "j" ? 1 : -1))]?.focus()
  }
})
function setTheme(dark: boolean) {
  document.documentElement.classList.toggle("dark", dark)
  theme.textContent = dark ? "Light mode" : "Dark mode"
  localStorage.setItem("theme", dark ? "dark" : "light")
}
theme.onclick = () => setTheme(!document.documentElement.classList.contains("dark"))
setTheme(localStorage.getItem("theme") === "dark")
window.addEventListener("hashchange", render)
void render()
