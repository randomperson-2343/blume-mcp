"""Dispatch. A self-contained, progressively enhanced, offline case report."""
from __future__ import annotations

import base64
import hashlib
import html
import math
import re
import textwrap
from collections import Counter


def esc(value) -> str:
    """Case data never becomes markup, an external URL, a selector or code."""
    return html.escape(str(value if value is not None else ""), quote=True)


def digest(content):
    return base64.b64encode(hashlib.sha256(content.encode("utf-8")).digest()).decode("ascii")


def money(cents):
    whole, fraction = divmod(abs(cents), 100)
    return f'{"−" if cents < 0 else ""}${whole:,}.{fraction:02}'


def mark():
    return ('<svg class="mark" viewBox="0 0 35 37" fill="none" aria-hidden="true">'
            '<path d="M4 2v21a13 13 0 1 0 13-13h-2M10 2v21a7 7 0 1 0 7-7h-2" '
            'stroke="currentColor" stroke-width="3"/>'
            '<circle cx="17" cy="23" r="2.5" fill="currentColor"/></svg>')


def contours():
    paths = []
    for i in range(46):
        t = i / 45
        paths.append(f'<path opacity="{0.27 + t*0.66:.2f}" d="M0 {195-33*t:.1f} '
                     f'C120 {198-65*t:.1f} 198 {9+238*t:.1f} 312 {97+58*t:.1f} '
                     f'S477 {301-434*t:.1f} 624 {92+46*t:.1f} S781 301 840 120"/>')
    return ('<svg class="etch" aria-hidden="true" viewBox="0 0 730 260" '
            'fill="none" stroke="currentColor" stroke-width=".9">' + ''.join(paths) + '</svg>')


def _node_icon(kind):
    key = kind.lower()
    if any(k in key for k in ('person', 'candidate', 'individual', 'employee')):
        path = 'M-8 8v-1a8 5 0 0 1 16 0v1M-4-4a4 4 0 1 0 8 0a4 4 0 1 0-8 0'
    elif any(k in key for k in ('event', 'vote', 'meeting')):
        path = 'M-8-6h16v13H-8zM-4-9v5M4-9v5M-8-2H8M-3 2l2 2 4-4'
    elif any(k in key for k in ('record', 'filing', 'document', 'bill')):
        path = 'M-6-9h8l4 4V9H-6zM2-9v5h4M-3 0h6M-3 4h5'
    else:
        path = 'M-9-3l9-6 9 6H-9M-6 0v5M-2 0v5M2 0v5M6 0v5M-9 8H9'
    return f'<path d="{path}" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" fill="none"/>'


def _map(entities, links, seq):
    """One readable overview. Keep every relationship in the list below."""
    if not entities:
        return '<p class="empty">No entities recorded.</p>'
    degree = Counter(ent for link in links for ent in (link['from'], link['to']))
    top = sorted(entities, key=lambda e: degree[e['id']], reverse=True)[:7]
    center = (275, 171)
    positions = {
        1: [center],
        2: [(150, 171), (400, 171)],
        3: [(275, 70), (125, 245), (425, 245)],
        4: [center, (275, 34), (98, 277), (452, 277)],
        5: [center, (107, 50), (443, 50), (107, 285), (443, 285)],
        6: [center, (275, 36), (93, 119), (457, 119), (154, 283), (396, 283)],
        7: [center, (174, 38), (376, 38), (94, 164), (456, 164), (174, 290), (376, 290)],
    }[len(top)]
    coords = {entity["id"]: xy for entity, xy in zip(top, positions)}
    edges, nodes, seen = [], [], Counter()
    for i, link in enumerate(links):
        a, b = link["from"], link["to"]
        if a not in coords or b not in coords or a == b:
            continue
        pair = frozenset((a, b))
        seen[pair] += 1
        if seen[pair] > 1:
            continue
        x, y = coords[a]
        X, Y = coords[b]
        d = math.hypot(X - x, Y - y)
        midx, midy = (X+x)/2 + (Y-y)*.095, (Y+y)/2 - (X-x)*.095
        if d > 325:
            midy -= 57
        path = f'M{x} {y}Q{midx:.1f} {midy:.1f} {X} {Y}'
        edges.append(f'<a href="#relation-{i}" data-ends="{seq[a]} {seq[b]}" class="wire">'
                     f'<title>{esc(link["label"])}</title><path class="hit" d="{path}"/>'
                     f'<path class="edge" d="{path}"/></a>')
    for i, (entity, (x, y)) in enumerate(zip(top, positions)):
        raw = str(entity["name"])
        lines = textwrap.wrap(raw, width=16)
        if len(lines) > 2:
            lines[1] = lines[1][:14] + '…'
        labels = ''.join(f'<text y="{j*18+39}" text-anchor="middle">{esc(word)}</text>'
                         for j, word in enumerate(lines[:2]))
        nodes.append(f'<a href="#relations" data-node="{seq[entity["id"]]}" '
                     f'class="node {"hub" if i==0 and len(top)>3 else ""}" '
                     f'transform="translate({x} {y})"><title>{esc(raw)} · {esc(entity["kind"])}</title>'
                     f'<circle class="halo" r="27"/><circle r="20"/>{_node_icon(entity["kind"])}{labels}</a>')
    extra = ('<p class="note">The map shows the seven most connected entities. '
             'The list includes every relationship.</p>' if len(entities) > 7 else '')
    return ('<svg class="map" viewBox="0 0 550 362" role="group" aria-label="Select an entity to see its connections">'
            + ''.join(edges + nodes) + '</svg>' + extra)


def _ledger(transactions, source, names):
    if not transactions:
        return ""
    obsolete = {t.get("replaces") for t in transactions}
    by_kind = {}
    rows = []
    for t in sorted(transactions, key=lambda t: t['date']):
        amount, kind = t['cents'], t['kind']
        retired = t['id'] in obsolete
        if not retired:
            by_kind[kind] = by_kind.get(kind, 0) + amount
        note = "Superseded" if retired else "Refund" if amount < 0 else "Current"
        if t.get('replaces'):
            note += ' · Replaces ' + str(t['replaces'])
        payer, payee = (names.get(t[k], t[k]) for k in ("payer", "payee"))
        rows.append(f'<tr class="{"retired" if retired else ""}"><td>{esc(t["date"])}<br>{esc(t["id"])}</td>'
                    f'<td>{esc(payer)} → {esc(payee)}<small>{esc(kind)} · {esc(note)}</small></td>'
                    f'<td class="value">{esc(money(amount))}</td><td>{source(t.get("source"), t.get("locator"))}</td></tr>')
    totals = ''.join(f'<div><span class="cap">{esc(kind)}</span><strong>{money(value)}</strong></div>'
                     for kind, value in by_kind.items())
    return f'''<section id="money"><h2>Follow the money</h2><p class="note">USD · Net by category, after amendments and refunds. Superseded entries stay visible and count once only through their replacements.</p>
    <div class="totals">{totals}</div><div class="scroll" tabindex="0" role="region" aria-label="Transactions">
    <table><thead><tr><th>Date / ID</th><th>Transfer</th><th class="value">Amount</th><th>Source</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div></section>'''


def _pages(text):
    pages = text.split("\f")
    return ''.join(f'<div class="sheet" data-page="{i}"><span class="cap">Page {i} / {len(pages)}</span>'
                   f'<p class="excerpt" dir="auto">{esc(page)}</p></div>' for i, page in enumerate(pages, 1))


def _social_trace(case,source):
    from social_import import extract
    try:posts=extract(case)
    except Exception:return '<p class="note">Social capture validation failed. Review the originals.</p>'
    if not posts:return ""
    ids={p["key"]:i for i,p in enumerate(posts)}
    entries=[]
    for i,p in enumerate(posts):
        refs=[(k,p[k]) for k in ("reply_to","quote_of","repost_of","edit_of") if p[k]]
        refs.extend(("cites",k) for k in p["refs"])
        links=[]
        for kind,target in refs:
            name=esc(kind.replace("_"," ")+" "+target)
            links.append(f'<a href="#social-{ids[target]}">{name}</a>' if target in ids else name+" (missing)")
        by=esc(p["author"] or "Unattributed")
        entries.append(f'<li id="social-{i}"><strong>{esc(p["platform"])} · {by}</strong> · {esc(p["at"])} '
            f'{source(p["source_id"])} <small>{esc(p["locator"])}</small>'
            f'<p dir="auto">{esc(p["text"][:300])}{"…" if len(p["text"])>300 else ""}</p>'
            f'<span class="note">{esc(p["key"])} · {esc(p["status"])} {" · ".join(links)}</span></li>')
    return ('<section id="public-posts"><h2>Traceline · Public posts</h2>'
        '<p class="note">Observed references only. Times are UTC. Follow a citation to its source post. '
        'Reposts and quotations do not establish endorsement or coordination.</p>'
        '<ol class="steps">'+"".join(entries)+'</ol></section>')

def render_html(case: dict) -> str:
    """Render only the provided record. No filesystem or network access."""
    if case.get("privacy") not in ("private", "public"):
        raise PermissionError("Exports are disabled for sealed or unrecognized cases.")
    sources, claims, entities, links = (case.get(k, []) for k in ('sources', 'claims', 'entities', 'links'))
    events = sorted(case.get("events", []), key=lambda e: e["date"])
    seq = {ent["id"]: i for i, ent in enumerate(entities)}
    names = {ent["id"]: ent["name"] for ent in entities}
    index = {s["id"]: i for i, s in enumerate(sources)}
    superseded = {c['replaces']: c["id"] for c in claims if c.get("replaces")}
    def status_of(c):
        return "superseded" if c["id"] in superseded else c["status"]
    claims = sorted(claims, key=lambda c: c["id"] in superseded)
    status_names = sorted({status_of(c) for c in claims})
    statuses = ''.join(f'<option value="{i}">{esc(s.title())}</option>' for i, s in enumerate(status_names))
    privacy = case.get('privacy', 'private')
    label = 'Public record' if privacy == 'public' else f'{esc(privacy)} · Plaintext export'
    title = esc(case.get("title") or "Untitled investigation")

    def source(key, locator=""):
        if key not in index:
            return '<span class="note">Missing source</span>' if key else ''
        i = index[key]
        match = re.fullmatch(r"p\. (\d{1,8})", locator or "")
        page = int(match[1]) if match else 1
        return (f'<a class="cite" href="#record-{i}" data-page="{page}" aria-label="Read source {esc(key)}" '
                f'title="{esc(sources[i]["title"])}">{esc(key)} <span aria-hidden="true">↗</span></a>')

    def count(items):
        return f'<sup>{len(items):02d}</sup>'

    findings = []
    for i, item in enumerate(claims):
        evidence = []
        status = status_of(item)
        amendment = ''
        if item.get("replaces"):
            amendment += ' · Replaces ' + esc(item["replaces"])
        if item["id"] in superseded:
            amendment += ' · Formerly ' + esc(item["status"]) + ' · See ' + esc(superseded[item["id"]])
        tone = {'verified': 'cool', 'corroborated': 'cool', 'contradicted': 'red',
                'disputed': 'red'}.get(status, '')
        for excerpt in item.get('evidence', []):
            evidence.append(f'<blockquote><p dir="auto">{esc(excerpt["quote"])}</p>'
                            f'<footer>{source(excerpt["source"], excerpt.get("locator"))} {esc(excerpt.get("locator"))}</footer></blockquote>')
        findings.append(f'''<details class="claim" data-status="{status_names.index(status)}" {"open" if i==0 else ""}>
          <summary><span class="cap {tone}"><i></i>{esc(status)}</span>
          <span class="code">{esc(item["id"])}{amendment}</span><b dir="auto">{esc(item["text"])}</b></summary>
          <div><p dir="auto">{esc(item["reason"])}</p>{''.join(evidence) or '<p class="note">No supporting excerpts recorded.</p>'}</div></details>''')

    relations = []
    for i, link in enumerate(links):
        a, b = link['from'], link['to']
        relations.append(f'''<li id="relation-{i}" data-ends="{seq.get(a,-1)} {seq.get(b,-1)}">
          <div><strong>{esc(names.get(a,a))}</strong> <span>{esc(link["label"])}</span>
          <strong>{esc(names.get(b,b))}</strong><small>{esc(link.get("date"))}</small></div>
          {source(link.get("source"), link.get("locator"))}</li>''')

    records = []
    for i, s in enumerate(sources):
        fingerprint = f'<div class="hash">File SHA-256 &nbsp; {esc(s["file_sha256"])}</div>' if s.get("file_sha256") else ''
        captured = f' · Retrieved {esc(s["retrieved"])}' if s.get("retrieved") else ''
        records.append(f'''<article id="record-{i}" class="record">
           <div class="cap">{esc(s["id"])} &nbsp; / &nbsp; {esc(s.get('date') or 'Undated')}</div>
           <h3 dir="auto">{esc(s['title'])}</h3><p>{esc(s.get('publisher'))} · {esc(s.get('origin'))}{captured}</p>
           <details><summary>Inspect source</summary><div>
           <p class="url">{esc(s.get('url'))}</p>
           <div class="hash">Text SHA-256 &nbsp; {esc(s.get('sha256') or 'Unavailable')}</div>{fingerprint}
           <div class="sheets">{_pages(s.get('text') or 'No text captured.')}</div></div></details></article>''')

    timeline = ''
    if events:
        rows = ''.join(f'<li><time>{esc(e["date"])}</time><div dir="auto">{esc(e["text"])}</div>'
                       f'{source(e.get("source"), e.get("locator"))}</li>' for e in events)
        timeline = f'''<section id="timeline"><h2>Timeline {count(events)}</h2>
           <div class="tools playback"><button id="play">▷ Replay</button>
           <input id="seek" aria-label="Replay through event" type="range" min="1" max="{len(events)}" value="{len(events)}">
           <output id="position">{len(events)} / {len(events)}</output></div>
           <ol id="events">{rows}</ol></section>'''

    alternatives = ''.join(f'<article><h3 dir="auto">{esc(a["text"])}</h3>'
                           f'<div class="cap">How to test it</div><p dir="auto">{esc(a["test"])}</p>'
                           f'{source(a.get("source"))}</article>' for a in case.get("alternatives", []))
    reviews = ''.join(f'<article><div class="cap">{"Independent review" if r.get("independent") else "Self review"}</div>'
                      f'<h3>{esc(r["reviewer"])}</h3><small>Reviewed revision {esc(r.get("scope","unknown"))}</small><p dir="auto">{esc(r["finding"])}</p>{source(r.get("source"))}</article>'
                      for r in case.get("reviews", []))
    next_steps = ''.join(f'<li dir="auto">{esc(item)}</li>' for item in case.get("next", []))
    history = ''.join(f'<li>R{esc(h.get("revision"))} · {esc(h.get("at"))} · {esc(h.get("action"))}</li>'
                      for h in case.get('history', []))
    money_section = _ledger(case.get('transactions', []), source, names)
    sections = [('findings', 'Claims'), ('traceline', 'Traceline'), ('timeline', 'Timeline'),
                ('money', 'Money'), ('parallax', 'Parallax'), ('sources', 'Sources')]
    public_posts=_social_trace(case,source)
    if public_posts:sections.insert(2,("public-posts","Posts"))
    nav = ''.join(f'<a href="#{key}">{name}</a>' for key, name in sections
                  if (key != 'timeline' or timeline) and (key != 'money' or money_section))
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; "
           f"style-src 'sha256-{digest(CSS)}'; script-src 'sha256-{digest(JS)}'")
    from engine import reviewed
    pending = not reviewed(case)
    draft = 'Draft · Independent review pending' if pending else 'Draft · Review recorded'
    law = any(s.get('kind') == 'introduced bill' for s in sources)
    note = ("Verified excerpts confirm wording only. Legal effect and current status require separate review."
            if law else "Statuses reflect the case record. Review the evidence behind each conclusion.")
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><meta name="format-detection" content="telephone=no,email=no,address=no,date=no">
<title>{title} · blume.</title><style>{CSS}</style></head><body>
<header><div class="wrap"><div class="brand">{mark()}blume<span>.</span></div>
<div class="edition cap">Dispatch</div><div class="privacy cap"><i></i>{label}</div>
<button id="print" class="tools"><svg viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M5 6V2h10v4M5 14H2V6h16v8h-3M5 11h10v7H5zM13 8.5h2"/></svg>Print</button></div></header>
<main class="wrap"><div class="hero">{contours()}<div class="context cap">Draft &nbsp; / &nbsp; {esc(case.get('id'))}
  &nbsp; / &nbsp; Revision {esc(case.get("revision"))} &nbsp; / &nbsp; {esc(case.get("mode"))}</div>
  <h1 dir="auto">{title}</h1><p dir="auto" class="question">{esc(case.get("question"))}</p>
  <p dir="auto" class="summary">{esc(case.get("summary"))}</p>
  <p class="caution">{note}</p>
</div><nav aria-label="Report sections">{nav}</nav>
<div class="split"><section id="findings"><div class="heading"><h2>Claims {count(claims)}</h2>
  <div class="controls tools"><input id="find" type="search" autocomplete="off" spellcheck="false" placeholder="Search claims" aria-label="Search claims and excerpts"><select id="filter" aria-label="Claim status"><option value="">All statuses</option>{statuses}</select></div></div><p id="none" hidden>No matching claims.</p>
  {''.join(findings) or '<p class="empty">No claims recorded.</p>'}</section>
<section id="traceline"><div class="heading"><h2>Traceline {count(links)}</h2>
  <button class="tools" id="reset" hidden>Show all</button></div>
  <div class="graph">{_map(entities, links, seq)}</div>
  <p class="note" id="legend" aria-live="polite">{"Select an entity to trace its connections. A connection alone does not establish influence." if entities else "No relationships to trace."}</p>
  <ul id="relations">{''.join(relations)}</ul></section></div>
{public_posts}{timeline}{money_section}
<section id="parallax"><h2>Parallax</h2><p class="note">Alternative explanations and review findings</p>
  <p class="cap review">{draft}</p>
  <div class="cards">{alternatives or '<p class="empty">Alternative explanations pending.</p>'}{reviews or '<p class="empty">Review pending.</p>'}</div>
  {f'<h3>Next steps</h3><ol class="steps">{next_steps}</ol>' if next_steps else ''}</section>
<section id="sources"><div class="heading"><h2>Sources {count(sources)}</h2>
  <input class="tools" type="search" id="search" aria-label="Search source text" autocomplete="off" spellcheck="false" placeholder="Search sources"></div>
  <div class="cards">{''.join(records) or '<p class="empty">No sources recorded.</p>'}</div>
  <p id="missing" hidden>No matching records.</p></section>
{f'<details class="history"><summary>Revision history</summary><ul>{history}</ul></details>' if history else ''}
<footer class="end">blume. &nbsp; / &nbsp; Dispatch &nbsp; · &nbsp; {label} &nbsp; · &nbsp; Source addresses are displayed as text only.</footer></main>
<dialog aria-label="Source record"><button id="close">Close ×</button>
<div class="reader"></div>
<div class="turns"><button id="prev">← Back</button><output id="sheet-no"></output><button id="forward">Next →</button></div></dialog>
<script>{JS}</script></body></html>'''


CSS = """
:root{color-scheme:dark;--bg:#101316;--panel:#171b1f;--line:#30373c;--ink:#f4f0e8;--sub:#acb7bf;--amber:#ffb36e;--steel:#99c6d4;--muted:#94a1ac;--mono:'SFMono-Regular',Consolas,'Liberation Mono',monospace;--serif:Georgia,'Times New Roman',serif}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif;overflow-wrap:anywhere}
a{color:inherit;text-decoration:none}
a:hover,summary:hover,button:hover{color:var(--amber)}
:focus-visible{outline:2px solid var(--amber);outline-offset:4px}
button,input,select{font:inherit;font-size:14px;color:var(--ink);background:var(--panel);border:1px solid #424b52;border-radius:6px;min-height:38px;padding:7px 13px;max-width:100%}
button,select,summary,input[type=range]{cursor:pointer}
input::placeholder{color:var(--sub)}
.controls{max-width:100%}
.enhanced .controls.tools:not([hidden]){display:flex!important;align-items:center;gap:8px}
#find{width:140px;min-width:0}
#filter{max-width:50%}
.review{margin:0 0 16px}
button svg{width:17px;height:17px;margin-right:8px;vertical-align:-3px}
button:hover,select:hover{border-color:var(--amber)}
[hidden],.tools{display:none!important}
.enhanced .tools:not([hidden]){display:inline-block!important}
.wrap{width:min(89%,1248px);margin:auto}
header{border-bottom:1px solid var(--line)}
header .wrap,.heading{display:flex;align-items:center;gap:20px;flex-wrap:wrap}
header .wrap{min-height:80px}
.mark{width:34px;height:35px;margin-right:10px;color:var(--amber)}
.brand{display:flex;align-items:center;font-size:34px;line-height:1;letter-spacing:-2px;font-weight:750}
.brand span,.cap,.wire:hover,.node:hover,.node:focus{color:var(--amber)}
.cap,.code,sup,.hash,small,output,time,.value,.end{font-family:var(--mono);font-size:12px}
.cap{text-transform:uppercase;letter-spacing:.11em;font-weight:500}
.edition{color:var(--sub);border-left:1px solid #3a4248;padding-left:20px;letter-spacing:.22em}
.privacy{margin-left:auto;letter-spacing:.07em}
i{display:inline-block;width:7px;height:7px;background:currentColor;border-radius:50%;margin-right:9px;vertical-align:1px}
.hero{position:relative;isolation:isolate;padding:clamp(36px,5vw,64px) 0 38px;overflow:hidden}
.etch{position:absolute;z-index:-1;right:-14%;top:5%;width:70%;height:90%;color:#e49051;opacity:.81;mask-image:linear-gradient(to right,transparent 12%,#000 48%,#000 73%,transparent 83%)}
h1,h2,h3,p{margin:0}
h1,h2{font-family:var(--serif);font-weight:400;line-height:1.08;letter-spacing:-.045em;text-wrap:balance}
h1{font-size:clamp(48px,5.6vw,84px);margin:18px 0 21px;max-width:70%}
h2{font-size:clamp(32px,3.2vw,44px);letter-spacing:-.035em}
h3{margin:10px 0;font-size:20px;line-height:1.35;font-weight:600;letter-spacing:-.018em}
h2 sup{color:var(--muted);letter-spacing:.03em;vertical-align:super}
.context:before{content:'';display:inline-block;vertical-align:4px;width:28px;height:2px;background:var(--amber);margin-right:12px}
.question,.summary,.caution{max-width:61%;text-wrap:pretty}
.question{font-size:clamp(18px,1.53vw,22px);line-height:1.43;letter-spacing:-.01em}
.summary{margin-top:12px;color:var(--sub);white-space:pre-line;line-height:1.6}
nav{display:flex;gap:clamp(24px,4vw,50px);border-block:1px solid #394148;overflow:auto;scrollbar-width:thin}
nav a{padding:15px 0;color:var(--sub);font-size:15px;font-weight:500}
nav a:first-child{color:var(--ink)}
nav a:hover{box-shadow:inset 0 -2px var(--amber)}
.split{display:grid;grid-template-columns:minmax(0,1.13fr) minmax(0,1fr);gap:5%}
section{min-width:0;padding:36px 0 42px;border-bottom:1px solid var(--line)}
.heading{justify-content:space-between;margin-bottom:22px;gap:14px;min-height:46px}
.note,.empty,small,output,.end,.hash,.code{color:var(--sub)}
.note,.empty{font-size:14px;line-height:1.55;margin:10px 0 20px}
.empty{color:var(--muted)}
small{display:block;margin-top:5px}
.url,.excerpt,.summary{white-space:pre-wrap}
.excerpt{font:17px/1.65 var(--serif);padding:16px 0}
.hash,.url,.history li{font-size:13px;line-height:1.55}
summary{list-style:none;position:relative;padding:14px 28px 14px 0;color:var(--amber);font-size:15px}
summary::-webkit-details-marker{display:none}
summary:after{content:'+';position:absolute;right:2px;top:10px;font-size:21px;color:var(--sub)}
details[open]>summary:after{content:'−';color:var(--amber)}
.claim{border-top:1px solid var(--line)}
.claim summary{padding-top:20px;padding-bottom:21px;color:var(--ink)}
.claim summary:after{top:15px}
.caution{font-size:14px;color:var(--steel);margin:14px 0 0}
.claim:first-of-type{border-top:none}
.claim:first-of-type summary{padding-top:0}
.claim:first-of-type summary:after{top:-4px}
.claim b{display:block;font-size:clamp(18px,1.5vw,21px);font-weight:550;line-height:1.4;letter-spacing:-.015em;margin-top:10px}
.claim summary:hover b{color:var(--amber)}
.claim .cap{margin-right:15px}
.claim .code{color:var(--muted)}
.cool{color:#90d7c2}
.red{color:#ffa18c}
.claim>div{padding-bottom:22px}
.claim>div>p{color:var(--sub);margin-top:-7px}
blockquote{background:#191e22;border-left:2px solid #93adba;padding:16px 20px;margin:18px 0 2px}
blockquote p{font:18px/1.48 var(--serif);white-space:pre-wrap}
blockquote footer{font-size:13px;color:var(--sub);margin-top:14px}
.cite{display:inline-block;color:var(--steel);background:#1c2a31;border:1px solid #344c57;border-radius:4px;font:13px/1.3 var(--mono);padding:5px 8px;vertical-align:middle;max-width:100%}
.cite:hover{border-color:var(--amber)}
blockquote .cite{margin-right:8px}
.graph{border-radius:8px;border:1px solid var(--line);background:radial-gradient(ellipse at center,#39495144,transparent 70%),radial-gradient(#95abbb26 1px,transparent 1px) 0 0/18px 18px,var(--panel);overflow:hidden}
.graph p{margin:20px}
.map{display:block;width:100%;padding:7px 0}
.wire{color:#8196a3}
.edge,.hit{fill:none;stroke:currentColor;stroke-width:1.6px}
.hit{stroke:transparent;stroke-width:14px}
.wire:hover .edge,.wire:focus .edge,.wire.active .edge{stroke:var(--amber);stroke-width:2.7px}
.node{color:var(--steel)}
.node circle{fill:#203038;stroke:currentColor;stroke-width:1.6px}
.node .halo{opacity:.25;stroke-width:1px}
.node text{font:15.5px/1.2 -apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif;font-weight:500;fill:var(--ink);stroke:#171c20;stroke-width:5;paint-order:stroke}
.hub,.node.active,.node:hover,.node:focus{color:var(--amber)}
.hub circle,.node.active circle,.node:hover circle{fill:#442f20}
.node.active .halo,.node:hover .halo{opacity:.75}
.node.active text,.node:hover text{fill:var(--amber)}
.dim{opacity:.3}
#relations,#events{list-style:none;padding:0;margin:0}
#relations li,#events li{display:flex;align-items:center;gap:14px;border-top:1px solid var(--line);padding:16px 0}
#relations li{font-size:15px}
#relations li div,#events li div{flex:1;min-width:0}
#relations strong{font-weight:550}
#relations div span{color:var(--sub)}
#relations li:target,.record:target{outline:1px solid var(--amber);outline-offset:5px}
.cite{max-width:40%}
.enhanced .playback.tools:not([hidden]){display:flex!important;gap:18px;align-items:center;margin:24px 0 18px}
#seek{flex:1;accent-color:var(--amber);min-width:40px;padding:0}
#play{min-width:110px}
#events time{font-size:14px;color:var(--sub);padding-right:16px}
#events li:before{content:'';background:var(--steel);border-radius:50%;width:7px;height:7px}
#events li.active:before{background:var(--amber);box-shadow:0 0 0 5px #ffac5033}
#events li.active time{color:var(--amber)}
.totals{display:flex;gap:30px;flex-wrap:wrap;margin-bottom:24px}
.totals strong{display:block;font-size:25px;font-weight:500;letter-spacing:-.03em}
.scroll{overflow:auto}
table{border-collapse:collapse;width:100%;min-width:570px;text-align:left}
th,td{padding:13px 18px 13px 0;border-top:1px solid var(--line);font-size:15px}
th{font-weight:500;color:var(--sub)}
td .cite{max-width:none}
.value{font-size:15px;text-align:right}
.retired{color:var(--muted)}
.retired .value{text-decoration:line-through}
.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-bottom:20px}
.cards article{padding:22px 24px;background:var(--panel);border:1px solid var(--line);border-radius:7px}
.cards article p,.history ul,dialog article p{color:var(--sub)}
.cards article h3+.cap{margin:18px 0 5px}
.cards .cite{margin-top:12px}
.record p.excerpt{color:var(--ink)}
.record details{margin-top:14px;border-top:1px solid var(--line)}
.record summary{padding-bottom:0}
.record details[open]>summary{padding-bottom:16px}
.steps,.history ul{padding-left:24px;margin-bottom:0}
.steps li+li,.history li+li{margin-top:10px}
.history{padding:10px 0;border-bottom:1px solid var(--line)}
.end{padding:30px 0 50px}
dialog{width:min(680px,94%);max-height:86vh;color:var(--ink);background:#171c20;border:1px solid #47515a;border-radius:10px;padding:26px}
dialog::backdrop{background:#040608cc}
#close{float:right;position:sticky;top:0;margin:0 0 8px 14px}
dialog h3{font-family:var(--serif);font-weight:400;font-size:30px}
dialog details summary{display:none}
dialog .url{padding-top:18px}
mark{color:#161616;background:#ffcb8a}
.sheets{margin-top:15px;max-height:500px;overflow:auto}
.sheet{padding-top:14px;border-top:1px solid var(--line)}
.hash{margin-top:8px;font-size:11px}
dialog .sheets{max-height:none;overflow:visible}
dialog .turns{position:sticky;bottom:-1px;display:flex;align-items:center;justify-content:space-between;background:#171c20;padding:10px 0;border-top:1px solid var(--line)}
dialog .turns button:disabled{opacity:.4}
#sheet-no{font-size:13px}
#sources .cards:has(>article:only-child){grid-template-columns:minmax(0,1fr)}

@media(max-width:940px){
.wrap{width:92%}
.split{grid-template-columns:minmax(0,1fr);gap:0}
.map{max-height:440px}
.question,.summary,.caution{max-width:76%}
.etch{opacity:.42;right:-20%}
}
@media(max-width:620px){
.wrap{width:90%}
header .wrap{gap:12px;min-height:66px}
.brand{font-size:27px}
.mark{width:28px;height:30px;margin-right:6px}
.edition{display:none}
.privacy{font-size:10px;max-width:40%}
#print{padding:6px 9px;font-size:13px}
#print svg{display:none}
.controls{width:100%}
#find{flex:1}
header .wrap{gap:8px}
.privacy{max-width:36%}
.hero{padding:32px 0 24px}
h1{font-size:clamp(42px,11vw,60px);margin:14px 0 16px;max-width:100%}
.etch{opacity:.2;right:-20%;height:150px;width:100%;top:0}
.question,.summary,.caution{max-width:100%}
.question{font-size:18px}
.summary{font-size:15px}
.context{font-size:10px}
nav{gap:22px}
nav a{padding:12px 0;font-size:14px}
section{padding:24px 0}
.cards{grid-template-columns:minmax(0,1fr)}
.cards article{padding:18px}
.heading{margin-bottom:16px}
.cap,.code{letter-spacing:.04em}
blockquote{margin-top:14px;padding:14px}
blockquote p{font-size:17px}
#events li{flex-wrap:wrap;gap:10px}
#events li time{width:85%}
#events li div{font-size:15px}
#events li div:last-child{flex-basis:100%}
#events li .cite{max-width:27%}
.enhanced .playback.tools:not([hidden]){gap:10px}
.node text{font-size:17px}
#search{width:48%}
dialog{padding:18px}
}
@media print{
:root{color-scheme:light;--bg:white;--ink:black;--sub:#333;--muted:#333;--line:#bbb;--panel:white;--amber:#7a3c03;--steel:#204d5a}
body{font-size:10pt;background:white}
.wrap{width:100%}
nav,dialog,.etch,.enhanced .tools:not([hidden]),.enhanced .playback.tools:not([hidden]),.enhanced .controls.tools:not([hidden]),#none,#missing,summary:after{display:none!important}
header .wrap{min-height:48px}
.hero{padding:18px 0}
h1{font-size:30pt;max-width:none}
h2{font-size:20pt}
h3,.claim b{font-size:13pt}
.question,.summary{max-width:none}
section{padding:16px 0}
.split,.cards{display:block}
.claim,.record,.map,tr,#relations li,#events li,blockquote,.cards article{break-inside:avoid}
.record,.cards article{margin-bottom:10px}
.node text{stroke:white}
.map{max-height:320px}
.graph,.node circle,blockquote,.cite{background:white;fill:white}
.claim .cap,.node,.wire{color:#333}
.claim[hidden],.record[hidden],.sheet[hidden],#relations li[hidden],#events li[hidden],details>div{display:block!important}
.dim{opacity:1}
details::details-content{content-visibility:visible;display:block}
.scroll,.sheets{overflow:visible;max-height:none}
table{min-width:0}
th,td,.value,small{font-size:9pt}
.excerpt,blockquote p{font-size:11pt}
}
"""


JS = """
'use strict';
(() => {
  const q = sel => document.querySelector(sel);
  const all = sel => Array.from(document.querySelectorAll(sel));
  const filter = q('#filter');
  const records = all('#sources .record');
  const search = q('#search');
  const dialog = q('dialog');

  const find = q('#find');
  const claims = all('.claim');
  filter.onchange = find.oninput = () => {
    const term = find.value.toLocaleLowerCase().trim();
    for (const el of claims) {
      el.hidden = (filter.value !== '' && filter.value !== el.dataset.status) ||
        !el.textContent.toLocaleLowerCase().includes(term);
    }
    q('#none').hidden = !claims.length || claims.some(el => !el.hidden);
  };
  search.oninput = () => {
    const term = search.value.toLocaleLowerCase().trim();
    for (const record of records) {
      record.hidden = !record.textContent.toLocaleLowerCase().includes(term);
      const pages = Array.from(record.querySelectorAll('.sheet'));
      const matches = pages.filter(el => el.textContent.toLocaleLowerCase().includes(term));
      pages.forEach(el => { el.hidden = matches.length > 0 && !el.textContent.toLocaleLowerCase().includes(term); });
      if (!record.hidden && term.length > 2 && matches.length) record.querySelector('details').open = true;
    }
    q('#missing').hidden = !records.length || records.some(el => !el.hidden);
  };
  q('#close').onclick = () => dialog.close();
  dialog.onclose = () => {
    q('#prev').onclick = null;
    q('#forward').onclick = null;
    dialog.querySelector('.reader').replaceChildren();
  };
  dialog.onclick = event => { if (event.target === dialog) dialog.close(); };
  for (const cite of all('a.cite')) {
    cite.addEventListener('click', event => {
      if (typeof dialog.showModal !== 'function') {
        search.value = '';
        search.oninput();
        return;
      }
      event.preventDefault();
      const copy = document.getElementById(cite.hash.slice(1)).cloneNode(true);
      copy.removeAttribute('id');
      copy.hidden = false;
      copy.querySelector('details').open = true;
      dialog.querySelector('.reader').replaceChildren(copy);
      const pages = Array.from(copy.querySelectorAll('.sheet'));
      let page = Math.max(1, Math.min(Number(cite.dataset.page), pages.length));
      const quote = cite.closest('blockquote')?.querySelector('p')?.textContent;
      if (quote) {
        const index = pages.findIndex(el => el.querySelector('p').textContent.includes(quote));
        if (index >= 0 && !pages[page - 1].querySelector('p').textContent.includes(quote)) page = index + 1;
        const p = pages[page - 1].querySelector('p');
        const text = p.textContent;
        const start = text.indexOf(quote);
        if (start >= 0) {
          const mark = document.createElement('mark');
          mark.textContent = quote;
          p.replaceChildren(text.slice(0,start), mark, text.slice(start + quote.length));
        }
      }
      function turn(n) {
        page = Math.min(Math.max(n, 1), pages.length);
        pages.forEach((el, i) => { el.hidden = i + 1 !== page; });
        q('#prev').disabled = page === 1;
        q('#forward').disabled = page === pages.length;
        q('#sheet-no').textContent = page + ' / ' + pages.length;
        q('.turns').hidden = pages.length < 2;
        dialog.scrollTop = 0;
        const mark = pages[page - 1].querySelector('mark');
        if (mark) dialog.scrollTop = mark.getBoundingClientRect().top - dialog.getBoundingClientRect().top - dialog.clientHeight / 3;
      }
      q('#prev').onclick = () => turn(page-1);
      q('#forward').onclick = () => turn(page+1);
      dialog.showModal();
      turn(page);
    });
  }

  const nodes = all('.node');
  const edges = all('.wire');
  const rows = all('#relations li');
  const reset = q('#reset');
  const legend = q('#legend');
  const instructions = legend.textContent;
  const match = (el, key) => el.dataset.ends.split(' ').includes(key);
  function select(node) {
    const key = node && node.dataset.node;
    const linked = new Set();
    let n = 0;
    for (const row of rows) {
      row.hidden = !!node && !match(row, key);
      if (!row.hidden) {
        n++;
        for (const id of row.dataset.ends.split(' ')) linked.add(id);
      }
    }
    for (const edge of edges) {
      edge.classList.toggle('active', !!node && match(edge, key));
      edge.classList.toggle('dim', !!node && !match(edge, key));
    }
    for (const el of nodes) {
      el.classList.toggle('active', el === node);
      el.classList.toggle('dim', !!node && el !== node && !linked.has(el.dataset.node));
      el.setAttribute('aria-pressed', String(el === node));
    }
    reset.hidden = !node;
    legend.textContent = node ? node.querySelector('title').textContent + ' · ' + n + (n === 1 ? ' connection' : ' connections') : instructions;
  }
  for (const node of nodes) {
    node.setAttribute('role','button');
    node.addEventListener('click', e => {
      e.preventDefault();
      select(node.classList.contains('active') ? null : node);
    });
    node.addEventListener('keydown', e => {
      if (e.key === ' ') {
        e.preventDefault();
        select(node.classList.contains('active') ? null : node);
      }
    });
  }
  reset.onclick = () => select(null);
  for (const edge of edges) edge.addEventListener('click', () => select(null));

  const events = all('#events li');
  let timer;
  const play = q('#play');
  const seek = q('#seek');
  function pause() {
    clearInterval(timer);
    timer = null;
    if (play) play.textContent = '▷ Replay';
  }
  if (events.length) {
    function show(count) {
      seek.value = count;
      q('#position').textContent = count + ' / ' + events.length;
      events.forEach((row, i) => {
        row.hidden = i >= count;
        row.classList.toggle('active', i === count-1);
      });
      if (count === events.length) pause();
    }
    seek.oninput = () => { pause(); show(Number(seek.value)); };
    play.onclick = () => {
      if (timer) {pause(); return;}
      show(Number(seek.value) === events.length ? 1 : Number(seek.value));
      if (events.length < 2) return;
      play.textContent = 'Ⅱ Pause';
      timer = setInterval(() => show(Number(seek.value)+1), 1800);
    };
    if (events.length < 2) q('.playback').hidden = true;
  }
  let closed = [];
  window.addEventListener('beforeprint', () => {
    pause();
    closed = all('main details:not([open])');
    closed.forEach(el => { el.open = true; });
  });
  window.addEventListener('afterprint', () => {
    closed.forEach(el => { el.open = false; });
  });
  q('#print').onclick = () => window.print();
  document.documentElement.classList.add('enhanced');
})();
"""
