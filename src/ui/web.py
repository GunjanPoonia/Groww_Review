"""Browser dashboard served at ``/``.

Original design inspired by mint/coral fintech dashboards: light + true-dark
themes, glass header, KPI tiles, themed theme cards, structured pulse/fee
sections, verbatim quote cards, and a floating approval gate.

All dynamic content is inserted with ``textContent`` / ``createElement`` so
verbatim review quotes can never inject markup.
"""
from __future__ import annotations

HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Groww Review Insights — Weekly Pulse</title>
<script>
(function(){try{var s=localStorage.getItem('growwPulseTheme');
if(s==='dark'||(!s&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches))
document.documentElement.classList.add('dark');}catch(e){}})();
</script>
<style>
:root{
  --bg:#f5f8f6; --surface:#ffffff; --surface-2:#f0f5f2; --ink:#1c2b25; --muted:#61736b;
  --border:#e2eae5; --mint:#00c896; --mint-ink:#003b2a; --mint-soft:#e3faf2;
  --coral:#eb5b3c; --coral-soft:#fff0ec; --coral-ink:#8c1d03;
  --indigo:#5b5bd6; --indigo-soft:#efefff; --amber:#d97706; --amber-soft:#fff5e6;
  --glass:rgba(255,255,255,.74); --glass-border:rgba(255,255,255,.85);
  --shadow:0 1px 2px rgba(28,43,37,.04),0 10px 30px rgba(28,43,37,.05);
  --hero-a:#0d2b23; --hero-b:#124a38;
}
html.dark{
  color-scheme:dark;
  --bg:#080a09; --surface:#111614; --surface-2:#19211d; --ink:#eef5f1; --muted:#9aada5;
  --border:#25302b; --mint:#00d09c; --mint-ink:#00271c; --mint-soft:#082b20;
  --coral:#ff8a6b; --coral-soft:#2e150e; --coral-ink:#ffb8a4;
  --indigo:#a5a1ff; --indigo-soft:#1c1b36; --amber:#fbbf24; --amber-soft:#2d210c;
  --glass:rgba(12,17,14,.76); --glass-border:rgba(255,255,255,.10);
  --shadow:0 1px 2px rgba(0,0,0,.35),0 12px 32px rgba(0,0,0,.35);
  --hero-a:#0b241c; --hero-b:#0e3b2c;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif;-webkit-font-smoothing:antialiased}
button,input,select{font:inherit}
a{color:var(--mint)}
.glass{background:var(--glass);-webkit-backdrop-filter:blur(18px) saturate(1.35);backdrop-filter:blur(18px) saturate(1.35);border-bottom:1px solid var(--border);box-shadow:0 1px 0 var(--glass-border)}
.topbar{position:sticky;top:0;z-index:30}
.topbar-in{max-width:1160px;margin:auto;padding:14px 22px;display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:12px}
.brand-mark{width:38px;height:38px;border-radius:12px;background:var(--mint);color:var(--mint-ink);display:grid;place-items:center;flex:none}
.brand h1{margin:0;font-size:18px;font-weight:700;letter-spacing:-.3px;line-height:1.2}
.brand p{margin:2px 0 0;font-size:12px;color:var(--muted)}
.top-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.pill-select,.icon-btn,.btn{border:1px solid var(--border);background:var(--surface);color:var(--ink);border-radius:999px;padding:8px 14px;font-size:13px;font-weight:600;cursor:pointer;transition:.15s ease}
.pill-select:hover,.icon-btn:hover,.btn:hover{border-color:var(--mint)}
.icon-btn{width:38px;height:38px;padding:0;display:grid;place-items:center;border-radius:12px}
.badge{display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;font-size:11.5px;font-weight:700;letter-spacing:.2px}
.badge.ok{background:var(--mint-soft);color:var(--mint-ink)}
.badge.warn{background:var(--amber-soft);color:var(--amber)}
.badge.err{background:var(--coral-soft);color:var(--coral-ink)}
html.dark .badge.ok{color:#7bf0c9}
.wrap{max-width:1160px;margin:0 auto;padding:24px 22px 150px;display:flex;flex-direction:column;gap:28px}
.hero{background:linear-gradient(125deg,var(--hero-a),var(--hero-b));color:#eafff7;border-radius:20px;padding:28px 30px;position:relative;overflow:hidden;box-shadow:var(--shadow)}
.hero:after{content:"";position:absolute;right:-70px;top:-90px;width:320px;height:320px;border-radius:50%;background:radial-gradient(circle,rgba(0,208,156,.28),transparent 68%);pointer-events:none}
.hero-top{display:flex;justify-content:space-between;align-items:flex-start;gap:18px;flex-wrap:wrap;position:relative;z-index:1}
.eyebrow{font-size:11px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#7bf0c9}
.hero h2{margin:8px 0 6px;font-size:26px;letter-spacing:-.6px;line-height:1.25}
.hero-sub{margin:0;color:#bfe0d3;font-size:13px}
.hero-chip{background:rgba(255,255,255,.10);border:1px solid rgba(255,255,255,.16);padding:6px 12px;border-radius:999px;font-size:12px;color:#d9f5ea}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:24px;position:relative;z-index:1}
.kpi{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.12);border-radius:14px;padding:14px 16px}
.kpi .label{font-size:11px;letter-spacing:.6px;text-transform:uppercase;color:#a9d3c2;font-weight:600}
.kpi .value{font-size:22px;font-weight:700;margin-top:4px;color:#fff;letter-spacing:-.4px}
.kpi .sub{font-size:11.5px;color:#a9d3c2;margin-top:2px}
.section-title{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px;flex-wrap:wrap}
.section-title h3{margin:0;font-size:17px;font-weight:700;letter-spacing:-.2px;display:flex;align-items:center;gap:10px}
.section-title h3:before{content:"";width:4px;height:19px;border-radius:4px;background:var(--mint)}
.section-title .hint{font-size:12px;color:var(--muted)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:20px 22px;box-shadow:var(--shadow)}
.themes{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.theme-card{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:18px 20px;box-shadow:var(--shadow);position:relative;overflow:hidden}
.theme-card:before{content:"";position:absolute;left:0;top:0;right:0;height:4px;background:var(--accent)}
.theme-head{display:flex;justify-content:space-between;align-items:center;gap:8px}
.rank{font-size:11px;font-weight:800;color:var(--accent);background:var(--accent-soft);padding:3px 9px;border-radius:999px}
.sent{font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px}
.sent.negative{background:var(--coral-soft);color:var(--coral-ink)}
.sent.positive{background:var(--mint-soft);color:var(--mint-ink)}
html.dark .sent.positive{color:#7bf0c9}
.theme-name{font-size:15px;font-weight:700;margin:12px 0 4px;line-height:1.35}
.theme-share{font-size:26px;font-weight:800;letter-spacing:-.6px;line-height:1.1}
.theme-share span{font-size:13px;font-weight:600;color:var(--muted);margin-left:6px}
.bar{height:7px;border-radius:99px;background:var(--surface-2);margin:12px 0 8px;overflow:hidden}
.bar i{display:block;height:100%;border-radius:99px;background:var(--accent)}
.theme-count{font-size:12px;color:var(--muted)}
.two-col{display:grid;grid-template-columns:1.12fr .88fr;gap:16px;align-items:start}
.card-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:14px}
.card-head h4{margin:0;font-size:15px;font-weight:700}
.copy{border:1px solid var(--border);background:var(--surface-2);color:var(--muted);border-radius:8px;padding:5px 11px;font-size:12px;font-weight:600;cursor:pointer}
.copy:hover{color:var(--ink);border-color:var(--mint)}
.pulse-body{display:flex;flex-direction:column;gap:8px;font-size:14px}
.pulse-body h5{margin:10px 0 2px;font-size:14px;font-weight:700}
.pulse-body .sec-label{margin:12px 0 2px;font-size:12px;font-weight:800;letter-spacing:.6px;text-transform:uppercase;color:var(--muted)}
.pulse-body ul,.pulse-body ol{margin:0;padding-left:20px}
.pulse-body li{margin:4px 0}
.pulse-quote{border-left:3px solid var(--mint);background:var(--surface-2);padding:9px 13px;border-radius:0 10px 10px 0;font-size:13px;margin:6px 0}
.pulse-quote .meta{display:block;color:var(--muted);font-size:11.5px;margin-top:4px}
.callout{background:var(--mint-soft);border:1px solid var(--mint);border-radius:14px;padding:16px 18px;display:flex;gap:12px;align-items:flex-start;margin-top:14px}
.callout .ico{width:26px;height:26px;border-radius:9px;background:var(--mint);color:var(--mint-ink);display:grid;place-items:center;flex:none;font-weight:800}
.callout h4{margin:0 0 3px;font-size:13px;font-weight:800;color:var(--mint-ink)}
html.dark .callout h4{color:#7bf0c9}
.callout p{margin:0;font-size:13.5px;color:var(--ink)}
.fee-statement{font-size:14px;font-weight:600;background:var(--coral-soft);border:1px solid var(--coral);color:var(--coral-ink);padding:12px 14px;border-radius:12px;margin-bottom:14px}
.num-list{list-style:none;margin:0;padding:0;counter-reset:n;display:flex;flex-direction:column;gap:9px}
.num-list li{counter-increment:n;display:flex;gap:10px;font-size:13.5px}
.num-list li:before{content:counter(n);width:22px;height:22px;border-radius:7px;background:var(--mint-soft);color:var(--mint-ink);font-size:11px;font-weight:800;display:grid;place-items:center;flex:none}
html.dark .num-list li:before{color:#7bf0c9}
.meta-foot{margin-top:16px;padding-top:12px;border-top:1px solid var(--border);display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;font-size:12px;color:var(--muted)}
.src-chip{display:inline-block;padding:3px 9px;background:var(--surface-2);border:1px solid var(--border);border-radius:999px;font-size:11.5px;text-decoration:none;color:var(--ink)}
.src-chip:hover{border-color:var(--mint)}
.quotes{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.quote-card{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:18px 20px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:10px}
.qmark{font-size:34px;line-height:.7;color:var(--mint);font-weight:800}
.qtext{font-size:13.5px;flex:1}
.qmeta{font-size:11.5px;color:var(--muted);border-top:1px solid var(--border);padding-top:9px;word-break:break-word}
.mail-head{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:12px;color:var(--muted);padding-bottom:10px;border-bottom:1px solid var(--border)}
.mail-subject{font-size:14px;font-weight:700;margin:12px 0 8px}
.mail-body{font-size:12.5px;color:var(--muted);max-height:250px;overflow:auto;white-space:pre-wrap;background:var(--surface-2);border:1px solid var(--border);border-radius:10px;padding:12px}
/* Floating approval gate */
.gate{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(20px + env(safe-area-inset-bottom,0px));z-index:40;width:min(920px,calc(100vw - 28px))}
.gate-bar{background:var(--glass);-webkit-backdrop-filter:blur(20px) saturate(1.4);backdrop-filter:blur(20px) saturate(1.4);border:1px solid var(--border);border-radius:999px;padding:9px 10px 9px 18px;box-shadow:0 12px 40px rgba(0,0,0,.14);display:flex;align-items:center;justify-content:space-between;gap:12px}
.gate-status{display:flex;align-items:center;gap:10px;font-size:13px;font-weight:600;min-width:0}
.dot{width:9px;height:9px;border-radius:50%;background:var(--mint);box-shadow:0 0 0 4px var(--mint-soft);flex:none}
.gate-status small{color:var(--muted);font-weight:500;display:block;font-size:11.5px}
.gate-actions{display:flex;gap:8px;flex:none}
.btn-primary{background:var(--mint);color:var(--mint-ink);border-color:var(--mint);border-radius:999px;padding:9px 16px;font-size:13px;font-weight:700;cursor:pointer;border:1px solid var(--mint)}
.btn-primary:hover{filter:brightness(.96)}
.btn-danger{background:var(--coral-soft);color:var(--coral-ink);border-color:var(--coral);border-radius:999px;padding:9px 16px;font-size:13px;font-weight:700;cursor:pointer}
.btn-ghost{background:transparent;color:var(--muted);border:1px solid var(--border);border-radius:999px;padding:8px 13px;font-size:12.5px;font-weight:600;cursor:pointer}
.gate-panel{display:none;background:var(--surface);border:1px solid var(--border);border-radius:18px;padding:20px;box-shadow:0 20px 60px rgba(0,0,0,.22);margin-bottom:10px;max-height:78vh;overflow:auto}
.gate.open .gate-panel{display:block}
.gate.open .gate-bar{border-radius:18px}
.panel-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:14px}
.panel-head h4{margin:0;font-size:16px}
.panel-head p{margin:3px 0 0;font-size:12.5px;color:var(--muted)}
.panel-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:14px}
.mini{border:1px solid var(--border);background:var(--surface-2);border-radius:12px;padding:12px 14px;font-size:12.5px}
.mini strong{display:block;font-size:11.5px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin-bottom:6px}
.mini .line{margin:3px 0}
.fields{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
.fields input{border:1px solid var(--border);background:var(--surface-2);color:var(--ink);border-radius:10px;padding:9px 12px;font-size:13px;flex:1;min-width:170px}
.panel-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.result{margin-top:12px;padding:11px 14px;border-radius:11px;font-size:12.5px;white-space:pre-wrap;display:none}
.result.show{display:block}
.result.ok{background:var(--mint-soft);border:1px solid var(--mint);color:var(--mint-ink)}
html.dark .result.ok{color:#7bf0c9}
.result.warn{background:var(--amber-soft);border:1px solid var(--amber);color:var(--ink)}
.result.err{background:var(--coral-soft);border:1px solid var(--coral);color:var(--coral-ink)}
.foot{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--muted);padding-top:14px;border-top:1px solid var(--border)}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,1fr)}.themes,.quotes{grid-template-columns:1fr}.two-col,.panel-grid{grid-template-columns:1fr}}
@media(max-width:620px){.wrap{padding:16px 14px 170px}.hero{padding:20px}.hero h2{font-size:21px}.kpis{grid-template-columns:1fr 1fr}.gate-status small{display:none}.gate-bar{padding:8px 8px 8px 14px}}
</style>
</head>
<body>
<header class="topbar glass">
  <div class="topbar-in">
    <div class="brand">
      <div class="brand-mark" aria-hidden="true">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3 13h4l2.5-7 4 12 2.5-5H21"/></svg>
      </div>
      <div>
        <h1>Groww Review Insights</h1>
        <p>Weekly product pulse · approval-gated drafts</p>
      </div>
    </div>
    <div class="top-actions">
      <select id="run-select" class="pill-select" aria-label="Select precomputed run"></select>
      <span id="health" class="badge ok">connecting…</span>
      <button id="theme-toggle" class="icon-btn" type="button" aria-label="Toggle dark mode" title="Toggle theme"></button>
      <button id="refresh" class="icon-btn" type="button" aria-label="Reload" title="Reload">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 3v6h-6"/></svg>
      </button>
    </div>
  </div>
</header>

<main class="wrap">
  <section class="hero">
    <div class="hero-top">
      <div>
        <div class="eyebrow">Product intelligence · reproducible 12-week window</div>
        <h2 id="hero-title">Weekly Product Pulse</h2>
        <p class="hero-sub" id="hero-sub">Loading precomputed run…</p>
      </div>
      <span class="hero-chip" id="hero-chip">validation —</span>
    </div>
    <div class="kpis">
      <div class="kpi"><div class="label">Reviews in window</div><div class="value" id="kpi-total">—</div><div class="sub">deduplicated &amp; dated</div></div>
      <div class="kpi"><div class="label">Substantive</div><div class="value" id="kpi-substantive">—</div><div class="sub">after noise filtering</div></div>
      <div class="kpi"><div class="label">Leading theme</div><div class="value" id="kpi-top">—</div><div class="sub" id="kpi-top-sub">—</div></div>
      <div class="kpi"><div class="label">Fee issue</div><div class="value" id="kpi-fee">—</div><div class="sub" id="kpi-fee-sub">—</div></div>
    </div>
  </section>

  <div id="warnings" class="badge warn" style="display:none;align-self:flex-start"></div>

  <section>
    <div class="section-title"><h3>Top themes</h3><span class="hint">Ranked by substantive review share</span></div>
    <div class="themes" id="themes"></div>
  </section>

  <section class="two-col">
    <div>
      <div class="section-title"><h3>Weekly product pulse</h3><button class="copy" id="copy-pulse" type="button">Copy pulse</button></div>
      <div class="card">
        <div class="pulse-body" id="pulse"></div>
        <div class="callout" id="observation"></div>
      </div>
    </div>
    <div>
      <div class="section-title"><h3>Fee explainer</h3><span class="hint" id="fee-status"></span></div>
      <div class="card">
        <div class="fee-statement" id="fee-statement"></div>
        <ol class="num-list" id="bullets"></ol>
        <div class="meta-foot">
          <div id="source-links" style="display:flex;gap:6px;flex-wrap:wrap"></div>
          <span id="last-checked"></span>
        </div>
      </div>
      <div class="card" style="margin-top:14px">
        <div class="card-head"><h4>Email draft preview</h4><span class="badge warn">auto_send: false</span></div>
        <div class="mail-head"><span>Draft only · nothing sent</span></div>
        <div class="mail-subject" id="subject"></div>
        <div class="mail-body" id="email-body"></div>
      </div>
    </div>
  </section>

  <section>
    <div class="section-title"><h3>What users are saying</h3><span class="hint">3 verbatim quotes · unedited</span></div>
    <div class="quotes" id="quotes"></div>
  </section>

  <div class="foot"><span>Precomputed runs only · no CSV clustering at request time</span><span>API docs: <a href="/docs">/docs</a> · <a href="/api/info">/api/info</a></span></div>
</main>

<div class="gate" id="gate">
  <div class="gate-panel" id="gate-panel" role="dialog" aria-label="Approval gate">
    <div class="panel-head">
      <div>
        <h4>Human approval gate</h4>
        <p>Nothing is written until a scoped token is issued. Only <code>notes.append_entry</code> and <code>email.create_draft</code> exist — no send capability.</p>
      </div>
      <button class="btn-ghost" id="gate-close" type="button">Hide</button>
    </div>
    <div class="panel-grid">
      <div class="mini">
        <strong>Doc entry · exactly six keys</strong>
        <div class="line" id="mini-date"></div>
        <div class="line" id="mini-themes"></div>
        <div class="line" id="mini-fee"></div>
        <div class="line" id="mini-links"></div>
      </div>
      <div class="mini">
        <strong>Email draft · delivery disabled</strong>
        <div class="line" id="mini-subject"></div>
        <div class="line">Status: draft · Auto-send: false</div>
        <div class="line">Payload source: exact validated preview</div>
      </div>
    </div>
    <div class="fields">
      <input id="approver" type="text" placeholder="Approver identity (e.g. pm@example.com)" autocomplete="off">
      <input id="reason" type="text" placeholder="Reject reason (optional)" autocomplete="off">
    </div>
    <div class="panel-actions">
      <button class="btn-primary" id="approve" type="button">Approve &amp; commit</button>
      <button class="btn-danger" id="reject" type="button">Reject</button>
      <button class="btn-ghost" id="audit-btn" type="button">View audit</button>
    </div>
    <div class="result" id="result" role="status"></div>
  </div>
  <div class="gate-bar">
    <div class="gate-status">
      <span class="dot" aria-hidden="true"></span>
      <span><span id="gate-label">Awaiting human approval</span><small id="gate-sub">Review the exact payload before any write</small></span>
    </div>
    <div class="gate-actions">
      <button class="btn-ghost" id="gate-toggle" type="button">Review payload</button>
      <button class="btn-primary" id="gate-quick" type="button">Approve</button>
    </div>
  </div>
</div>

<script>
(function(){
'use strict';
var $=function(id){return document.getElementById(id);};
var currentRun=null, docPayload=null, emailPayload=null, warnings=[];

function el(tag,cls,text){var n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined&&text!==null)n.textContent=String(text);return n;}
function clear(n){while(n.firstChild)n.removeChild(n.firstChild);}
function api(path,opt){return fetch(path,opt).then(function(r){return r.json().then(function(b){return{ok:r.ok,status:r.status,body:b};});});}
function num(n){return Number(n||0).toLocaleString('en-IN');}
function setResult(text,kind){var r=$('result');r.textContent=text;r.className='result show'+(kind?' '+kind:'');}

/* Theme toggle */
var sun='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
var moon='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
function syncTheme(){var dark=document.documentElement.classList.contains('dark');$('theme-toggle').innerHTML=dark?sun:moon;$('theme-toggle').setAttribute('aria-label',dark?'Switch to light mode':'Switch to dark mode');}
$('theme-toggle').addEventListener('click',function(){var d=document.documentElement.classList.toggle('dark');try{localStorage.setItem('growwPulseTheme',d?'dark':'light');}catch(e){}syncTheme();});
syncTheme();

/* KPI data from run summary when available */
async function loadSummary(runId){
  var s=await api('/api/runs/'+encodeURIComponent(runId));
  if(!s.ok)return;
  var m=s.body.manifest||{};
  if(m.total_reviews)$('kpi-total').textContent=num(m.total_reviews);
  if(m.substantive_reviews)$('kpi-substantive').textContent=num(m.substantive_reviews);
  if(m.window_start&&m.window_end)$('hero-sub').textContent='Window '+m.window_start+' → '+m.window_end+' · observed '+m.observed_start+' → '+m.observed_end+' · run '+runId;
  if(m.seed!==undefined)$('hero-chip').textContent='deterministic · seed '+m.seed;
}

var ACCENTS=[
  {c:'var(--coral)',s:'var(--coral-soft)'},
  {c:'var(--indigo)',s:'var(--indigo-soft)'},
  {c:'var(--amber)',s:'var(--amber-soft)'}
];

/* Safe markdown-ish renderer for the pulse text */
function renderPulse(text){
  var box=$('pulse');clear(box);
  var lines=String(text||'').split('\n');
  var list=null,ol=null,skipObservation=false;
  lines.forEach(function(line){
    var t=line.trim();
    /* Key observation is shown in the highlighted callout below — don't repeat it. */
    if(/^\*\*Key observation:\*\*$/.test(t)){skipObservation=true;list=null;ol=null;return;}
    if(skipObservation){
      if(/^\*\*[^*]+\*\*:?$/.test(t)||/^#{1,6}\s/.test(t))skipObservation=false;
      else return;
    }
    if(!t){list=null;ol=null;return;}
    if(/^#{1,6}\s/.test(t)){list=null;ol=null;box.appendChild(el('h5',null,t.replace(/^#{1,6}\s/,'')));return;}
    if(/^\*\*[^*]+\*\*:?$/.test(t)){list=null;ol=null;box.appendChild(el('div','sec-label',t.replace(/\*\*/g,'').replace(/:$/,'')));return;}
    var q=t.match(/^- "(.*)"\s*—\s*(.*)$/);
    if(q){list=null;ol=null;var d=el('div','pulse-quote');d.appendChild(el('div',null,'“'+q[1]+'”'));d.appendChild(el('span','meta',q[2]));box.appendChild(d);return;}
    if(/^-\s+/.test(t)){
      if(!list){list=el('ul');box.appendChild(list);}ol=null;
      list.appendChild(el('li',null,t.replace(/^-\s+/,'')));return;
    }
    var n=t.match(/^\d+\.\s+(.*)$/);
    if(n){if(!ol){ol=el('ol');box.appendChild(ol);}list=null;ol.appendChild(el('li',null,n[1]));return;}
    list=null;ol=null;box.appendChild(el('div',null,t));
  });
}

function extractQuoteCards(pulseText){
  var out=[];
  String(pulseText||'').split('\n').forEach(function(line){
    var m=line.trim().match(/^- "(.*)"\s*—\s*(.*)$/);
    if(m){
      var parts=m[2].split(/\s*\(/);
      out.push({text:m[1],source:(parts[0]||'').trim(),id:(parts[1]||'').replace(/\)$/,'').trim()});
    }
  });
  return out.slice(0,3);
}

function extractObservation(pulseText){
  var m=String(pulseText||'').match(/\*\*Key observation:\*\*\s*([\s\S]*?)(?:\n\n|\n\*\*|$)/);
  return m?m[1].trim():'';
}

async function loadPreview(runId){
  currentRun=runId;
  var res=await api('/api/runs/'+encodeURIComponent(runId)+'/preview');
  if(!res.ok){setResult('Preview unavailable: '+JSON.stringify(res.body),'err');return;}
  var p=res.body,doc=p.doc_payload,email=p.email_payload;
  docPayload=doc;emailPayload=email;warnings=p.warnings||[];
  $('hero-title').textContent='Weekly Product Pulse — '+doc.date;
  $('warnings').style.display=warnings.length?'inline-flex':'none';
  $('warnings').textContent='Warnings: '+warnings.join(' · ');

  var themes=(doc.top_themes||[]).slice(0,3);
  var tbox=$('themes');clear(tbox);
  themes.forEach(function(t,i){
    var a=ACCENTS[i%ACCENTS.length];
    var card=el('div','theme-card');card.style.setProperty('--accent',a.c);card.style.setProperty('--accent-soft',a.s);
    var head=el('div','theme-head');
    head.appendChild(el('span','rank','#'+(i+1)));
    head.appendChild(el('span','sent '+(t.sentiment||'').toLowerCase(),t.sentiment||''));
    card.appendChild(head);
    card.appendChild(el('div','theme-name',t.theme));
    var sh=el('div','theme-share',t.share_pct+'%');sh.appendChild(el('span',null,'share'));card.appendChild(sh);
    var bar=el('div','bar');var fill=el('i');fill.style.width=Math.min(100,Number(t.share_pct)||0)+'%';bar.appendChild(fill);card.appendChild(bar);
    card.appendChild(el('div','theme-count',num(t.review_count)+' reviews'));
    tbox.appendChild(card);
  });
  if(themes.length){
    $('kpi-top').textContent=themes[0].share_pct+'%';
    $('kpi-top-sub').textContent=themes[0].theme;
  }
  $('fee-status').textContent='fee explainer';
  $('fee-statement').textContent=doc.identified_fee_issue||'';
  $('kpi-fee').textContent=(doc.identified_fee_issue||'').split(':')[0]||'—';
  $('kpi-fee-sub').textContent='from review evidence';

  var bl=$('bullets');clear(bl);
  (doc.explanation_bullets||[]).forEach(function(b){bl.appendChild(el('li',null,b));});
  var links=$('source-links');clear(links);
  (doc.source_links||[]).forEach(function(u){var a=el('a','src-chip',u);a.href=u;a.target='_blank';a.rel='noopener';links.appendChild(a);});
  var checked=String(email.body||'').match(/Last checked:\s*(\S+)/);
  $('last-checked').textContent=checked?('Last checked: '+checked[1]):'Offline link checks';

  $('subject').textContent=email.subject||'';
  $('email-body').textContent=email.body||'';
  renderPulse(doc.weekly_pulse);

  var obs=extractObservation(doc.weekly_pulse);
  $('observation').style.display=obs?'flex':'none';
  if(obs){clear($('observation'));$('observation').appendChild(el('div','ico','✦'));var c=el('div');c.appendChild(el('h4',null,'Key observation'));c.appendChild(el('p',null,obs));$('observation').appendChild(c);}

  var qbox=$('quotes');clear(qbox);
  extractQuoteCards(doc.weekly_pulse).forEach(function(q){
    var card=el('div','quote-card');card.appendChild(el('div','qmark','“'));
    card.appendChild(el('div','qtext',q.text));
    card.appendChild(el('div','qmeta',(q.source?'Google Play · '+q.source:'')+(q.id?' · '+q.id:'')));
    qbox.appendChild(card);
  });

  $('mini-date').textContent='Date: '+doc.date;
  $('mini-themes').textContent='Top themes: '+(themes.map(function(t){return t.theme;}).join(', '));
  $('mini-fee').textContent='Fee issue: '+(doc.identified_fee_issue||'').split(':')[0];
  $('mini-links').textContent='Sources: '+(doc.source_links||[]).join(', ');
  $('mini-subject').textContent='Subject: '+email.subject;
  setResult('');
  loadSummary(runId);
}

async function init(){
  var h=await api('/api/health');
  $('health').textContent=h.ok?('runs: '+h.body.bundled_runs):'health error';
  if(!h.ok||!h.body.bundled_runs)$('health').className='badge warn';
  var r=await api('/api/runs');
  var sel=$('run-select');clear(sel);
  (r.body.runs||[]).forEach(function(id){var o=el('option',null,id);o.value=id;sel.appendChild(o);});
  if(sel.options.length)await loadPreview(sel.value);
  else{$('hero-sub').textContent='No bundled runs found';setResult('No bundled runs found','err');}
}

/* Gate interactions */
function setGate(open){$('gate').classList.toggle('open',open);$('gate-toggle').textContent=open?'Hide payload':'Review payload';}
$('gate-toggle').addEventListener('click',function(){setGate(!$('gate').classList.contains('open'));});
$('gate-close').addEventListener('click',function(){setGate(false);});
$('gate-quick').addEventListener('click',function(){setGate(true);$('approver').focus();});
$('run-select').addEventListener('change',function(e){loadPreview(e.target.value);});
$('refresh').addEventListener('click',init);
$('copy-pulse').addEventListener('click',function(){
  if(!docPayload)return;
  if(navigator.clipboard)navigator.clipboard.writeText(docPayload.weekly_pulse).then(function(){$('copy-pulse').textContent='Copied ✓';setTimeout(function(){$('copy-pulse').textContent='Copy pulse';},1800);});
});
function approver(){var v=$('approver').value.trim();if(!v){setResult('Approver identity required. No writes occurred.','err');return null;}return v;}

$('approve').addEventListener('click',async function(){
  var who=approver();if(!who||!currentRun)return;
  setResult('Requesting scoped approval token…','');
  var a=await api('/api/runs/'+encodeURIComponent(currentRun)+'/approval',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({approver:who,reject:false,reason:''})});
  if(!a.ok||!a.body.token){setResult('Approval blocked: '+JSON.stringify(a.body),'err');return;}
  setResult('Committing approved payloads…','');
  var c=await api('/api/runs/'+encodeURIComponent(currentRun)+'/commit',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:a.body.token})});
  if(!c.ok){setResult('Commit blocked: '+JSON.stringify(c.body),'err');return;}
  var r=c.body.results||{};
  setResult('Status: '+c.body.status+'\n'+
    'notes.append_entry → '+((r['notes.append_entry']||{}).result||'')+'\n'+
    'email.create_draft → '+((r['email.create_draft']||{}).result||'')+'\n'+
    'Draft only — nothing was sent.',c.body.status==='done'?'ok':'warn');
  $('gate-label').textContent='Committed · '+c.body.status;
  $('gate-sub').textContent='Audit recorded in ephemeral /tmp runtime';
});

$('reject').addEventListener('click',async function(){
  var who=approver();if(!who||!currentRun)return;
  var r=await api('/api/runs/'+encodeURIComponent(currentRun)+'/approval',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({approver:who,reject:true,reason:$('reason').value.trim()||'no reason'})});
  setResult(r.ok?'Rejected — no writes occurred. ('+r.body.status+')':'Reject blocked: '+JSON.stringify(r.body),r.ok?'warn':'err');
  if(r.ok){$('gate-label').textContent='Rejected';$('gate-sub').textContent='No notes or draft created';}
});

$('audit-btn').addEventListener('click',async function(){
  if(!currentRun)return;
  var a=await api('/api/runs/'+encodeURIComponent(currentRun)+'/audit');
  var ev=(a.body.events||[]).map(function(e){return JSON.stringify(e);}).join('\n');
  setResult(ev||'No audit events yet (ephemeral /tmp storage).','');
});

init();
})();
</script>
</body>
</html>
"""
