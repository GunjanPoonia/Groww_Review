"""Phase 8/10 — lightweight browser UI served at ``/``.

Reads only the existing precomputed-run API. Dynamic text is inserted with
``textContent`` so verbatim review quotes can never inject markup.
"""
from __future__ import annotations

HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Groww Review Pulse</title>
<style>
  :root { --bg:#f6f8fb; --card:#fff; --ink:#1b2430; --muted:#5b6775; --line:#e2e8f0; --green:#0f7b4f; --red:#b42318; --blue:#1254c4; }
  * { box-sizing:border-box; }
  body { margin:0; font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; color:var(--ink); background:var(--bg); }
  header { background:#14233a; color:#fff; padding:22px 28px; }
  header h1 { margin:0; font-size:22px; letter-spacing:.2px; }
  header p { margin:6px 0 0; opacity:.85; font-size:13px; }
  main { max-width:1080px; margin:24px auto 60px; padding:0 18px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:18px 20px; margin-bottom:16px; }
  .row { display:flex; flex-wrap:wrap; gap:12px; align-items:center; }
  .badge { display:inline-block; padding:3px 9px; border-radius:999px; font-size:12px; font-weight:600; }
  .ok { background:#e6f6ee; color:var(--green); }
  .warn { background:#fff4e5; color:#9a5b00; }
  .err { background:#fdecea; color:var(--red); }
  h2 { font-size:16px; margin:0 0 12px; }
  h3 { font-size:14px; margin:18px 0 6px; color:var(--muted); text-transform:uppercase; letter-spacing:.5px; }
  code, pre { font-family:ui-monospace,Consolas,monospace; }
  pre { white-space:pre-wrap; word-break:break-word; background:#f8fafc; border:1px solid var(--line); border-radius:8px; padding:14px; margin:0; font-size:13px; }
  table { width:100%; border-collapse:collapse; }
  th, td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); font-size:14px; }
  th { color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; }
  ul { margin:6px 0; padding-left:20px; }
  li { margin:5px 0; }
  a { color:var(--blue); }
  input, select, textarea { padding:8px 10px; border:1px solid var(--line); border-radius:6px; font:inherit; }
  button { padding:9px 16px; border:0; border-radius:6px; font-weight:600; cursor:pointer; color:#fff; }
  .btn-approve { background:var(--green); }
  .btn-reject { background:var(--red); }
  .btn-neutral { background:#475467; }
  button:disabled { opacity:.55; cursor:not-allowed; }
  .muted { color:var(--muted); font-size:13px; }
  #status { margin-top:12px; white-space:pre-wrap; font-size:13px; }
  .quote { border-left:3px solid #cbd5e1; padding:6px 12px; margin:8px 0; background:#fafbfc; font-size:13px; }
  .quote .meta { color:var(--muted); font-size:12px; margin-top:4px; }
</style>
</head>
<body>
<header>
  <h1>Groww Review Pulse</h1>
  <p>Precomputed weekly insights · human approval gate · draft only (no send capability)</p>
</header>
<main>
  <div class="card">
    <div class="row">
      <strong>Run:</strong>
      <select id="run-select"></select>
      <span id="health" class="badge ok">loading…</span>
      <button class="btn-neutral" id="refresh">Refresh</button>
    </div>
    <div id="warnings" class="muted" style="margin-top:8px;"></div>
  </div>

  <div class="card" id="preview-card" style="display:none;">
    <h2>DOC payload — exactly six keys</h2>
    <div class="row" style="justify-content:space-between;"><strong id="doc-date"></strong><span id="version-badge" class="badge ok"></span></div>
    <h3>Top themes</h3>
    <table><thead><tr><th>#</th><th>Theme</th><th>Reviews</th><th>Share</th><th>Sentiment</th></tr></thead><tbody id="themes"></tbody></table>

    <h3>Weekly pulse</h3>
    <pre id="pulse"></pre>

    <h3>Identified fee issue</h3>
    <p id="fee"></p>

    <h3>Supporting user quotes (verbatim)</h3>
    <div id="quotes"></div>

    <h3>Explanation bullets</h3>
    <ul id="bullets"></ul>

    <h3>Official source links</h3>
    <ul id="links"></ul>

    <h3>Email payload — draft only</h3>
    <p><strong>Subject:</strong> <span id="subject"></span> &nbsp; <span class="badge warn">auto_send: false</span></p>
    <pre id="email-body"></pre>
  </div>

  <div class="card">
    <h2>Approval gate (MCP capabilities)</h2>
    <p class="muted">Allowed capabilities: <code>notes.append_entry</code> (append-only) and <code>email.create_draft</code> (draft only). No token → no tool call. Reject leaves notes/drafts stores untouched.</p>
    <div class="row">
      <input id="approver" placeholder="Approver identity (e.g. pm@example.com)" size="38" />
      <input id="reason" placeholder="Reject reason" size="24" />
      <button class="btn-approve" id="approve">Approve &amp; commit</button>
      <button class="btn-reject" id="reject">Reject</button>
      <button class="btn-neutral" id="audit-btn">View audit</button>
    </div>
    <div id="status"></div>
  </div>
</main>
<script>
const $ = (id) => document.getElementById(id);
let currentRun = null;
let preview = null;

function setStatus(text, kind) {
  const el = $("status");
  el.textContent = text;
  el.className = kind ? "badge " + kind : "";
  el.style.display = text ? "block" : "none";
}
function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
function addText(parent, tag, text, cls) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (cls) el.className = cls;
  parent.appendChild(el);
  return el;
}
function api(path, options) { return fetch(path, options).then((r) => r.json().then((body) => ({ ok: r.ok, status: r.status, body }))); }

async function loadPreview(runId) {
  currentRun = runId;
  const res = await api(`/api/runs/${encodeURIComponent(runId)}/preview`);
  if (!res.ok) { setStatus(JSON.stringify(res.body), "err"); return; }
  preview = res.body;
  const doc = preview.doc_payload;
  const email = preview.email_payload;
  $("preview-card").style.display = "block";
  $("doc-date").textContent = "Date: " + doc.date;
  $("version-badge").textContent = "artifact_version " + preview.artifact_version;
  $("warnings").textContent = (preview.warnings || []).length ? "Warnings: " + preview.warnings.join(" · ") : "No warnings";
  $("pulse").textContent = doc.weekly_pulse;
  $("fee").textContent = doc.identified_fee_issue;
  $("bullets").innerHTML = "";
  (doc.explanation_bullets || []).forEach((b) => addText($("bullets"), "li", b));
  $("links").innerHTML = "";
  (doc.source_links || []).forEach((url) => {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.href = url; a.target = "_blank"; a.rel = "noopener"; a.textContent = url;
    li.appendChild(a); $("links").appendChild(li);
  });
  const themes = $("themes");
  themes.innerHTML = "";
  (doc.top_themes || []).forEach((t, i) => {
    const tr = document.createElement("tr");
    [i + 1, t.theme, t.review_count, t.share_pct + "%", t.sentiment].forEach((v) => addText(tr, "td", String(v)));
    themes.appendChild(tr);
  });
  const quotes = $("quotes");
  quotes.innerHTML = "";
  (doc.weekly_pulse.match(/^- ".*?".*$/gm) || []).forEach((line) => {
    const div = addText(quotes, "div", "", "quote");
    addText(div, "div", line);
  });
  $("subject").textContent = email.subject;
  $("email-body").textContent = email.body;
  setStatus("");
}

async function init() {
  const h = await api("/api/health");
  $("health").textContent = h.ok ? `bundled_runs: ${h.body.bundled_runs}` : "health error";
  if (!h.ok || !h.body.bundled_runs) $("health").className = "badge warn";
  const r = await api("/api/runs");
  const sel = $("run-select");
  sel.innerHTML = "";
  (r.body.runs || []).forEach((id) => {
    const opt = document.createElement("option");
    opt.value = id; opt.textContent = id;
    sel.appendChild(opt);
  });
  if (sel.options.length) await loadPreview(sel.value);
  else { $("preview-card").style.display = "none"; setStatus("No bundled runs found", "err"); }
}

$("run-select").addEventListener("change", (e) => loadPreview(e.target.value));
$("refresh").addEventListener("click", init);

function identity() {
  const v = $("approver").value.trim();
  if (!v) { setStatus("Approver identity required. No writes occurred.", "err"); return null; }
  return v;
}

$("approve").addEventListener("click", async () => {
  const approver = identity();
  if (!approver || !currentRun) return;
  setStatus("Requesting scoped approval token…");
  const a = await api(`/api/runs/${encodeURIComponent(currentRun)}/approval`, {
    method: "POST", headers: {"Content-Type":"application/json"},
    body: JSON.stringify({ approver, reject: false, reason: "" })
  });
  if (!a.ok || !a.body.token) { setStatus("Approval blocked: " + JSON.stringify(a.body), "err"); return; }
  setStatus("Committing approved payloads…");
  const c = await api(`/api/runs/${encodeURIComponent(currentRun)}/commit`, {
    method: "POST", headers: {"Content-Type":"application/json"},
    body: JSON.stringify({ token: a.body.token })
  });
  if (!c.ok) { setStatus("Commit blocked: " + JSON.stringify(c.body), "err"); return; }
  const res = c.body.results || {};
  setStatus(
    `Status: ${c.body.status}\n` +
    `notes.append_entry: ${(res["notes.append_entry"] || {}).result || ""} (ok=${!!(res["notes.append_entry"] || {}).ok})\n` +
    `email.create_draft: ${(res["email.create_draft"] || {}).result || ""} (ok=${!!(res["email.create_draft"] || {}).ok})\n` +
    `Draft only — nothing was sent.`,
    c.body.status === "done" ? "ok" : "warn"
  );
});

$("reject").addEventListener("click", async () => {
  const approver = identity();
  if (!approver || !currentRun) return;
  const r = await api(`/api/runs/${encodeURIComponent(currentRun)}/approval`, {
    method: "POST", headers: {"Content-Type":"application/json"},
    body: JSON.stringify({ approver, reject: true, reason: $("reason").value.trim() || "no reason" })
  });
  setStatus(r.ok ? "Rejected — no writes occurred. (" + r.body.status + ")" : "Reject blocked: " + JSON.stringify(r.body), r.ok ? "warn" : "err");
});

$("audit-btn").addEventListener("click", async () => {
  if (!currentRun) return;
  const a = await api(`/api/runs/${encodeURIComponent(currentRun)}/audit`);
  const events = (a.body.events || []).map((e) => JSON.stringify(e)).join("\n");
  setStatus(events || "No audit events yet (ephemeral /tmp storage).", "");
});

init();
</script>
</body>
</html>
"""
