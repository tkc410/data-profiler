"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
let selected = null;

async function api(path, opts) {
  const r = await fetch(path, opts);
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
  return d;
}

function renderList(datasets) {
  $("datasets").innerHTML = datasets
    .map((d) => `<button class="ds" data-id="${esc(d.id)}"><span class="n">${esc(d.name)}</span><div class="b">${esc(d.blurb)}</div></button>`)
    .join("");
  document.querySelectorAll(".ds").forEach((b) => (b.onclick = () => selectSample(b.dataset.id)));
}

// Minimal, safe Markdown: headings, bold, inline code, pipe tables, and bullet/numbered lists. Escaped first.
function md(src) {
  const lines = esc(src).split("\n");
  let html = "", inList = false, table = null;
  const inline = (t) => t.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+?)`/g, "<code>$1</code>");
  const cells = (ln) => ln.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  const flushTable = () => { if (table) { html += `<table>${table}</table>`; table = null; } };
  for (const ln of lines) {
    if (/^\s*\|.*\|\s*$/.test(ln)) {
      const c = cells(ln);
      if (/^\s*\|?[\s:|-]+\|?\s*$/.test(ln) && c.every((x) => /^:?-+:?$/.test(x) || x === "")) continue; // separator row
      if (table === null) { flushTable(); table = ""; table += `<tr>${c.map((x) => `<th>${inline(x)}</th>`).join("")}</tr>`; }
      else table += `<tr>${c.map((x) => `<td>${inline(x)}</td>`).join("")}</tr>`;
      continue;
    }
    flushTable();
    const li = ln.match(/^\s*[-*]\s+(.*)/) || ln.match(/^\s*\d+\.\s+(.*)/);
    if (li) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${inline(li[1])}</li>`; continue; }
    if (inList) { html += "</ul>"; inList = false; }
    if (ln.startsWith("# ")) html += `<h1>${inline(ln.slice(2))}</h1>`;
    else if (ln.startsWith("## ")) html += `<h2>${inline(ln.slice(3))}</h2>`;
    else if (ln.trim()) html += `<p>${inline(ln)}</p>`;
  }
  if (inList) html += "</ul>";
  flushTable();
  return html;
}

function num(v) { return typeof v === "number" ? v.toLocaleString() : esc(v); }

function sensitiveBox(p) {
  if (!p.sensitive.length)
    return `<div class="card"><h3>Sensitive columns</h3><p style="color:var(--ok)">Nothing sensitive found — no PII patterns matched and no column names hinted at personal data.</p></div>`;
  const rows = p.sensitive
    .map((s) => `<div class="sensrow"><code>${esc(s.column)}</code> — <b>${esc(s.kind)}</b>
      <span class="rec ${esc(s.recommendation)}">${esc(s.recommendation)}</span>
      <div class="tag">confidence ${Math.round(s.confidence * 100)}% · matched ${Math.round(s.match_rate * 100)}% of values · via ${esc(s.validator)}</div></div>`)
    .join("");
  return `<div class="sensbox"><h3>⚠ Sensitive columns — mask or drop before this goes anywhere</h3>${rows}
    <p class="tag" style="margin-top:10px">Values are never shown here — only counts, a match rate, and (in the schema) redacted samples.</p></div>`;
}

function schemaTable(p) {
  const head = `<tr><th>Column</th><th>Type</th><th>Nulls</th><th>Distinct</th><th>Sensitive</th><th>Range / samples</th></tr>`;
  const body = p.schema.map((c) => {
    let range = "";
    if ((c.type === "integer" || c.type === "float") && c.min !== null) range = `min ${num(c.min)} / max ${num(c.max)}`;
    else if ((c.type === "date" || c.type === "date_of_birth") && c.min !== null) range = `${esc(c.min)} → ${esc(c.max)}`;
    else if (c.min_length !== null) range = `len ${c.min_length}–${c.max_length}`;
    const samp = c.samples && c.samples.length ? ` <span class="tag">e.g. ${c.samples.slice(0, 3).map(esc).join(", ")}</span>` : "";
    const sens = c.sensitive ? `<td class="sens">${esc(c.sensitive.kind)}</td>` : `<td class="tag">—</td>`;
    return `<tr><td><code>${esc(c.name)}</code></td><td>${esc(c.type)}</td>
      <td>${c.null_count} <span class="tag">(${Math.round(c.null_pct * 100)}%)</span></td>
      <td>${c.distinct_count}</td>${sens}<td>${range}${samp}</td></tr>`;
  }).join("");
  return `<div class="card"><h3>Schema</h3><table>${head}${body}</table></div>`;
}

function qualityCard(p) {
  if (!p.quality.length) return `<div class="card"><h3>Data-quality issues</h3><p style="color:var(--ok)">None detected — the columns are well-formed.</p></div>`;
  const items = p.quality.map((q) => `<li><code>${esc(q.column)}</code> — <b>${esc(q.issue)}</b>: ${esc(q.detail)}</li>`).join("");
  return `<div class="card"><h3>Data-quality issues</h3><ul>${items}</ul></div>`;
}

function render(d) {
  const p = d.profile;
  $("main").innerHTML = `
    <div class="card"><h3>Overview</h3>
      <div class="stat">
        <div><b>${num(p.rows)}</b> rows</div>
        <div><b>${p.columns}</b> columns</div>
        <div><b>${esc(p.format.toUpperCase())}</b> ${esc(p.source)}</div>
        <div><b>${p.sensitive.length}</b> sensitive</div>
        <div><b>${p.quality.length}</b> quality issues</div>
      </div>
    </div>
    ${sensitiveBox(p)}
    ${schemaTable(p)}
    ${qualityCard(p)}
    <div class="narr">${md(d.narrative)}</div>`;
  window.scrollTo(0, 0);
}

async function selectSample(id) {
  selected = id;
  document.querySelectorAll(".ds").forEach((b) => b.classList.toggle("sel", b.dataset.id === id));
  $("main").innerHTML = '<div class="loading">profiling…</div>';
  try {
    render(await api(`/api/profile?id=${encodeURIComponent(id)}`));
  } catch (e) {
    $("main").innerHTML = `<p style="color:var(--risk)">Could not profile: ${esc(e.message)}</p>`;
  }
}

async function runPaste() {
  const text = $("paste").value;
  if (!text.trim()) { $("main").innerHTML = '<p class="hint">Paste some CSV or JSON first.</p>'; return; }
  document.querySelectorAll(".ds").forEach((b) => b.classList.remove("sel"));
  $("main").innerHTML = '<div class="loading">profiling…</div>';
  try {
    render(await api("/api/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, format: $("fmt").value }),
    }));
  } catch (e) {
    $("main").innerHTML = `<p style="color:var(--risk)">Could not profile: ${esc(e.message)}</p>`;
  }
}

(async () => {
  $("run").onclick = runPaste;
  try {
    const datasets = await api("/api/datasets");
    renderList(datasets);
    if (datasets[0]) selectSample(datasets[0].id);
  } catch (e) {
    $("datasets").innerHTML = `<p style="color:var(--risk)">${esc(e.message)}</p>`;
  }
})();
