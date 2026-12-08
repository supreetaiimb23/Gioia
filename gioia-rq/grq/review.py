"""Local web page for the researcher: research questions, runs, checkpoints, structure, outputs.

    grq review STUDY [--port 8765]

Serves on 127.0.0.1 only. Every action is the researcher's (actor human:$USER) and goes through
qls's own Session methods, so qls's rules and event log apply exactly as with `qls respond`.
Long work (agent sessions, benchmark, probes) runs in background jobs whose logs show on the page.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from .page import e, page, plural, table
from .study import Study, StudyError

TOKEN = secrets.token_urlsafe(16)
USER = f"human:{os.environ.get('USER', 'researcher')}"


class Jobs:
    def __init__(self):
        self.items: list[dict] = []
        self.lock = threading.Lock()

    def busy(self, key: str) -> bool:
        return any(j["key"] == key and j["state"] == "running" for j in self.items)

    def start(self, key: str, title: str, fn) -> None:
        with self.lock:
            if self.busy(key):
                raise StudyError(f"{key} is already busy: wait for its job to finish.")
            job = {"id": len(self.items) + 1, "key": key, "title": title, "state": "running", "log": [],
                   "started": time.strftime("%H:%M:%S"), "ended": None}
            self.items.append(job)

        def say(msg):
            job["log"].append(f"[{time.strftime('%H:%M:%S')}] {msg}")

        def run():
            try:
                fn(say)
                job["state"] = "done"
            except Exception as exc:  # noqa: BLE001 - shown to the researcher
                say(f"ERROR: {exc}")
                say(traceback.format_exc(limit=3))
                job["state"] = "failed"
            job["ended"] = time.strftime("%H:%M:%S")

        threading.Thread(target=run, daemon=True).start()


JOBS = Jobs()


STAGES = [("calibrate", "Calibrate"), ("first_order", "1st-order"), ("themes", "Themes"),
          ("dimensions", "Dimensions"), ("revise", "Revise")]
STATUS_LOZ = {"open": "info", "waiting": "warn", "closed": "ok", "running": "warn", "done": "ok", "failed": "bad"}


def _hidden(fields: dict) -> str:
    return "".join(f"<input type=hidden name={k} value='{e(str(v))}'>" for k, v in {**fields, "token": TOKEN}.items())


def _form(action: str, fields: dict, button: str, cls: str = "", extra: str = "") -> str:
    return (f"<form method=post action='{action}' style='display:inline'>{_hidden(fields)}{extra}"
            f"<button class='{cls}'>{e(button)}</button></form>")


def _reason_form(action: str, fields: dict, button: str, placeholder: str = "reason") -> str:
    return (f"<details style='display:inline-block'><summary class='btn outline'>{e(button)}</summary>"
            f"<form method=post action='{action}' class=pop>{_hidden(fields)}"
            f"<label>Reason (kept in the run's log)<input type=text name=reason placeholder='{e(placeholder)}' required></label>"
            f"<div class=form-actions><button class=primary>{e(button)}</button></div></form></details>")


def _revise_form(fields: dict, label: str, desc: str) -> str:
    return (f"<details style='display:inline-block'><summary class='btn outline'>Revise</summary>"
            f"<form method=post action='/revise' class=pop>{_hidden(fields)}"
            f"<label>Label<input type=text name=label value='{e(label)}'></label>"
            f"<label>Description<textarea name=description rows=2>{e(desc)}</textarea></label>"
            f"<label>Why (required)<input type=text name=reason required></label>"
            f"<div class=form-actions><button class=primary>Save</button></div></form></details>")


def _loz(text: str, kind: str = "") -> str:
    return f"<span class='loz {kind}'>{e(text)}</span>"


def _steps(stage: str | None, done: list, mini: bool = False) -> str:
    ids = [s for s, _ in STAGES]
    cur = ids.index(stage) if stage in ids else -1
    out = []
    for i, (sid, label) in enumerate(STAGES):
        cls = "done" if i < cur or sid in done else ("now" if i == cur else "")
        out.append(f"<div class='step {cls}'><span>{e(label)}</span></div>")
    return f"<div class='steps{' mini' if mini else ''}'>{''.join(out)}</div>"


def _shell(study: Study, title: str, body: str, active: str = "") -> str:
    tabs = "".join(f"<a href='{h}'{' aria-current=page' if active == k else ''}>{e(t)}</a>"
                   for k, h, t in (("study", "/", "Study"), ("compare", "/compare", "Compare")))
    top = (f"<header class=topbar><a class=brand href='/' aria-label='Home'><img src='/brand/iimb.png' alt='IIM Bangalore logo'>"
           f"<span class=brand-title><b>Gioia Coding</b><span>{e(study.name)}</span></span></a>"
           f"<nav class=tabs-top>{tabs}</nav></header>")
    foot = ("<footer class=foot><div class=credit><img src='/brand/csitm.png' alt='CSITM logo'>"
            "<div><b>Developed by CSITM, IIM Bangalore</b><span>Centre for Software and Information Technology Management</span></div></div>"
            "<span class='small mut'>Runs on this computer · transcripts are anonymised before any model sees them</span></footer>")
    return page(title, body, top=top, bottom=foot)


def _jobs_html(key: str | None = None) -> str:
    items = [j for j in JOBS.items if key is None or j["key"] == key][-6:]
    if not items:
        return ""
    rows = []
    for j in reversed(items):
        rows.append(f"<details {'open' if j['state'] == 'running' else ''} class=row style='display:block'><summary>"
                    f"{_loz(j['state'], STATUS_LOZ[j['state']])} <b>{e(j['title'])}</b> "
                    f"<span class='small mut'>{e(j['started'])}{' – ' + e(j['ended']) if j['ended'] else ''}</span></summary>"
                    f"<pre>{e(chr(10).join(j['log'][-40:]))}</pre></details>")
    refresh = "<meta http-equiv=refresh content=10>" if any(j["state"] == "running" for j in items) else ""
    return (refresh + "<div class=sec-title><h2>Activity</h2></div><div class=panel>" + "".join(rows) + "</div>")


ACCEPT = ".docx,.doc,.txt,.md,.pdf,.rtf,.odt,.html,.htm"


def _sources_html(study: Study) -> str:
    import json

    rep = {}
    f = study.prepared / "prep_report.json"
    if f.exists():
        rep = {x["id"]: x for x in json.loads(f.read_text(encoding="utf-8")).get("sources", [])}
    rows = []
    for s in study.sources:
        r = rep.get(s["id"])
        obs = s["kind"] == "observation"
        info = (f"{r['chars']:,} characters · speakers {e(', '.join(r['speaker_labels']) or '—')}" if r else "not prepared yet")
        warn = "".join(f"<div class='callout warning small'>{e(w)}</div>" for w in (r or {}).get("warnings", []))
        rows.append(f"<div class=row><span class='icon{' obs' if obs else ''}'>{e(s['id'][:3].upper())}</span>"
                    f"<div class=grow><b>{e(s['participant'])}</b> {_loz(s['kind'], 'disc' if obs else '')}"
                    f"<div class='small mut'>{e(s['id'])} · {e(s['file'])} · {info}</div>{warn}</div></div>")
    up = ("<form method=post action='/upload' enctype='multipart/form-data' class=panel-body style='background:var(--sunken)'>"
          f"<input type=hidden name=token value='{TOKEN}'><div class=form-row>"
          f"<label>Files: Word, PDF, text, RTF<input type=file name=file multiple required accept='{ACCEPT}'></label>"
          "<label>Kind<select name=kind><option value=interview>Interview</option>"
          "<option value=observation>Observation notes</option></select></label>"
          "<label>Participant (optional)<input type=text name=participant placeholder='e.g. Doctor 3 (Ortho)'></label></div>"
          "<div class=form-actions><button class=primary>Upload and prepare</button></div></form>")
    body = "".join(rows) or "<div class=empty>No transcripts yet. Upload the first one below.</div>"
    return (f"<div class=sec-title><h2>Transcripts</h2><span class='small mut'>{len(study.sources)} total</span></div>"
            f"<div class=panel>{body}{up}</div>")


def _redact_html(study: Study) -> str:
    terms = study.redact_terms
    chips = " ".join(f"<span class=chip>{e(k)} → {e(v)}</span>" for k, v in sorted(terms.items())) or \
        "<span class=mut>None yet.</span>"
    return ("<div class=sec-title><h2>Names to hide</h2><span class='small mut'>replaced before any text reaches the model</span></div>"
            f"<div class=panel><div class=panel-body>{chips}</div>"
            "<form method=post action='/redact' class=panel-body style='background:var(--sunken);border-top:1px solid var(--line)'>"
            f"<input type=hidden name=token value='{TOKEN}'><div class=form-row>"
            "<label style='margin-top:0'>Name in the transcripts<input type=text name=term required placeholder='e.g. City Hospital'></label>"
            "<label style='margin-top:0'>Replace with<input type=text name=replacement placeholder='[Hospital A]'></label>"
            "<div class=form-actions style='align-items:end;margin:0'><button class=primary>Hide and prepare again</button></div>"
            "</div></form></div>")


def home(study: Study) -> str:
    from .driver import step_state

    ready = (study.gos_root / "qls.toml").exists()
    runs = {r["id"]: r for r in study.runs()} if ready else {}
    rqs = study.research_questions()
    L = study.levels
    b = [f"<div class=head><div><h1>{e(study.name)}</h1>"
         f"<p class=sub>Gioia coding driven by your research question. Same transcripts, a different question, a different structure.</p>"
         f"<div class=meta><span class=chip>model {e(study.model)}</span><span class=chip>"
         f"{e(L['concept'])} › {e(L['theme'])} › {e(L['dimension'])}</span></div></div>"
         f"<div class=actions><a class='btn outline' href='/compare'>Compare questions</a></div></div>",
         "<div class=stats>"
         f"<div class=stat><b>{len(study.sources)}</b><span>transcripts</span></div>"
         f"<div class=stat><b>{len(rqs)}</b><span>research questions</span></div>"
         f"<div class=stat><b>{len(runs)}</b><span>runs</span></div>"
         f"<div class=stat><b>{sum(1 for r in runs.values() if r.get('status') == 'waiting')}</b><span>waiting for you</span></div></div>"]
    if not ready:
        b.append("<div class='callout brand'><b>Not set up yet.</b> Prepare the transcripts and load them before the first run. "
                 + _form("/setup", {}, "Prepare and load transcripts", "primary") + "</div>")

    b.append("<div class=sec-title><h2>Research questions</h2></div>")
    for rq in rqs:
        mine = [r for r in runs if r == rq.id or r.startswith(rq.id + "-")]
        rows = []
        for rid in mine:
            try:
                s = study.session(rid)
                stt = s.status()
                st = step_state(study, rid)
                cnt = stt["objects"]
                stage = stt["stage"]["id"] if stt.get("stage") else None
                rows.append(
                    f"<div class=row><div style='min-width:150px'><a href='/run/{quote(rid)}'><b>{e(rid)}</b></a><div>"
                    f"{_loz(stt['status'], STATUS_LOZ.get(stt['status'], ''))}</div></div>"
                    f"<div class=grow>{_steps(stage, st['done'], mini=True)}</div>"
                    f"<div class='small mut' style='min-width:170px;text-align:right'>{cnt.get('dimension', 0)} dimensions · "
                    f"{cnt.get('theme', 0)} themes<br>{cnt.get('concept', 0)} concepts · {cnt.get('quote', 0)} quotes</div>"
                    f"<a class='btn outline sm' href='/run/{quote(rid)}'>Open</a></div>")
            except Exception as exc:  # noqa: BLE001
                rows.append(f"<div class=row><b>{e(rid)}</b> <span class=bad>{e(str(exc))}</span></div>")
        sens = rq.sensitizing_concepts or study.base_context.get("sensitizing_concepts", "")
        create = _form("/create", {"rq": rq.id}, "Start a run" if not mine else "Another run (reliability check)",
                       "primary sm" if not mine else "outline sm") if ready else ""
        b.append(f"<div class=panel><div class=panel-body style='padding-bottom:12px'>"
                 f"<div style='display:flex;gap:12px;justify-content:space-between;align-items:flex-start'>"
                 f"<div>{_loz(rq.id, 'brand')}<h3 style='font-size:16px;margin:8px 0 4px'>{e(rq.question)}</h3>"
                 f"{f'<p class=small><span class=mut>Lens:</span> {e(sens)}</p>' if sens else ''}</div>"
                 f"<div class=actions>{create}</div></div></div>"
                 f"{''.join(rows) if rows else ''}</div>")

    b.append("<div class=sec-title><h2>Ask a new research question</h2></div>"
             "<form method=post action='/ask' class=card>"
             f"<input type=hidden name=token value='{TOKEN}'>"
             "<label style='margin-top:0'>Research question<textarea name=question rows=2 required "
             "placeholder='e.g. How do junior doctors use the EMR to negotiate with seniors?'></textarea></label>"
             "<div class=form-row>"
             "<label>Short name<input type=text name=rq required pattern='[A-Za-z0-9_-]{1,40}' placeholder='rq-juniors'></label>"
             "<label>Stance (optional)<input type=text name=stance placeholder='Who is asking, from which view'></label>"
             "<label>Lens / sensitizing concepts (optional)<input type=text name=sensitizing_concepts placeholder='e.g. Bourdieu, sensemaking'></label>"
             "</div><div class=form-actions><button class=primary>Create run</button></div></form>")
    b.append(_sources_html(study))
    b.append(_redact_html(study))
    b.append(_jobs_html())
    return _shell(study, study.name, "".join(b), "study")


def run_page(study: Study, run: str) -> str:
    from .driver import step_state
    from .extract import load

    s = study.session(run)
    stt = s.status()
    r = s.run
    L = study.levels
    stage = stt["stage"]["id"] if stt.get("stage") else None
    st_done = step_state(study, run)["done"]
    done = stage in st_done
    cnt = stt["objects"]

    acts = []
    if r["status"] == "waiting":
        acts.append(_form("/resume", {"run": run}, "Resume the agent", "primary"))
    else:
        label = "Next stage" if done else f"Run stage: {dict(STAGES).get(stage, stage)}"
        acts.append(_form("/step", {"run": run}, label, "primary"))
        acts.append(_form("/auto", {"run": run}, "Run all (approve all)", "outline"))
    acts.append(_form("/export", {"run": run}, "Export", "outline"))
    b = [f"<div class=crumbs><a href='/'>{e(study.name)}</a> / {e(run)}</div>",
         f"<div class=head><div><h1>{e(r['intent'].get('research_question', ''))}</h1>"
         f"<div class=meta>{_loz(run, 'brand')}{_loz(r['status'], STATUS_LOZ.get(r['status'], ''))}"
         f"<span>{e(stt['stage']['title'] if stt.get('stage') else '')}{' · done, review then continue' if done else ''}</span></div></div>"
         f"<div class=actions>{''.join(acts)}</div></div>",
         f"<div class=card>{_steps(stage, st_done)}</div>",
         "<div class=stats>" + "".join(f"<div class=stat><b>{cnt.get(k, 0)}</b><span>{e(n)}</span></div>" for k, n in (
             ("dimension", plural(L["dimension"]).lower()), ("theme", plural(L["theme"]).lower()),
             ("concept", plural(L["concept"]).lower()), ("quote", "quotes"))) + "</div>"]

    tools = [f"<a class='btn outline sm' href='/file/{quote(run)}/report'>GOS report</a>"]
    if study.cfg.get("reference"):
        tools.append(_form("/benchmark", {"run": run}, "Benchmark vs paper", "outline sm"))
        tools.append(_form("/benchmark", {"run": run, "judge": "1"}, "Benchmark + judged match", "outline sm"))
        tools.append(_form("/probe", {"run": run}, "Probe model priors", "outline sm"))
    outs = sorted((study.out / run).glob("*")) if (study.out / run).exists() else []
    outs += sorted(study.out.glob(f"benchmark_{run}.html"))
    files = " ".join(f"<a class=chip href='/out/{quote(str(p.relative_to(study.out)))}'>{e(p.name)}</a>" for p in outs)
    b.append(f"<div class=panel><div class=panel-head>Outputs and checks<div class=actions>{' '.join(tools)}</div></div>"
             f"<div class=panel-body>{files or '<span class=mut>Nothing exported yet. Export makes Excel, the figure, a MAXQDA project and the report.</span>'}</div></div>")
    b.append(_jobs_html(run))

    evs = s.L.events(run)
    last = max([x["seq"] for x in evs if x["action"] in ("resume", "setup", "stage")] or [0])
    cps = [x for x in evs if x["action"] == "checkpoint" and x["seq"] > last]
    if cps or r["status"] == "waiting":
        b.append("<div class=sec-title><h2>The agent is asking</h2></div>")
        for c in cps:
            qs = "".join(f"<li>{e(q)}</li>" for q in c["params"].get("questions") or [])
            b.append(f"<div class='callout warning' style='color:var(--fg)'><b>{e(c['params']['summary'])}</b><ul>{qs}</ul></div>")
        b.append("<form method=post action='/answer' class=card>"
                 f"<input type=hidden name=token value='{TOKEN}'><input type=hidden name=run value='{e(run)}'>"
                 "<label style='margin-top:0'>Your answer or direction<textarea name=text rows=3 required></textarea></label>"
                 "<div class=form-actions><button class=primary>Send answer</button></div></form>")

    props = [x for x in s.codebook()["entries"] if x["status"] == "proposed"]
    if props:
        b.append(f"<div class=sec-title><h2>Codebook proposals</h2><span class='small mut'>{len(props)} to review</span></div>")
        rows = [[f"<span class=id>{e(x['id'])}</span><b>{e(x['label'])}</b>", e(x.get("definition") or ""),
                 e(" / ".join(v for v in (x.get("use_when"), x.get("not_when")) if v)),
                 _form("/approve", {"run": run, "id": x["id"]}, "Approve", "primary sm") + " " + _reason_form("/reject", {"run": run, "id": x["id"]}, "Reject")]
                for x in props]
        b.append("<div class=panel>" + table(["Proposal", "Definition", "Use when / not when", ""], rows) + "</div>")

    unc = [m for m in s.memos()["memos"] if m["kind"] in ("uncertainty", "negative-case")]
    if unc:
        b.append(f"<div class=sec-title><h2>Uncertainty and negative cases</h2><span class='small mut'>{len(unc)}</span></div><div class=panel>" + "".join(
            f"<div class=row><div class=grow>{_loz(m['kind'], 'warn')} <span class='small mut'>about {e(', '.join(m['about']))}</span>"
            f"<p class=small style='margin-top:4px'>{e(m['text'])}</p></div></div>" for m in unc) + "</div>")

    st = load(study, run)
    quotes: dict[str, list] = {}
    for row in st.rows:
        quotes.setdefault(row.concept_id, []).append(row)

    def edit(n):
        return (f"<div class=actions style='margin-top:8px'>{_revise_form({'run': run, 'id': n['id']}, n.get('label') or '', n.get('description') or '')}"
                f"{_reason_form('/reject', {'run': run, 'id': n['id']}, 'Reject')}</div>")

    def concept(c):
        qs = "".join(f"<blockquote class=q>“{e(q.text)}”<div class='small mut' style='margin-top:4px'>{e(q.participant)} · {e(q.segment)}"
                     f"{' · ' + e(q.reason) if q.reason else ''}</div></blockquote>" for q in quotes.get(c["id"], []))
        n = len(quotes.get(c["id"], []))
        return (f"<details class=concept><summary><span class=id>{e(c['id'])}</span><b class=c>{e(c.get('label') or '')}</b> "
                f"<span class=chip>{n} quote{'s' if n != 1 else ''}</span></summary>"
                f"<p class='small mut' style='margin-top:6px'>{e(c.get('description') or '')}</p>{qs}{edit(c)}</details>")

    def group(n, level, kids_html):
        ans = "".join(f"<div class='callout brand small'><b>Answers the question:</b> {e(a)}</div>" for a in n.get("answers") or [])
        name = L["dimension"] if level == "dim" else L["theme"]
        return (f"<div class='card lvl{' theme' if level == 'theme' else ''}'>"
                f"<div class='small mut' style='text-transform:uppercase;letter-spacing:.04em;font-weight:700;font-size:11px'>{e(name)}</div>"
                f"<div style='font-size:{16 if level == 'dim' else 15}px'><span class=id>{e(n['id'])}</span>"
                f"<b class={'d' if level == 'dim' else 't'}>{e(n.get('label') or '')}</b></div>"
                f"<p class='small mut' style='margin-top:4px'>{e(n.get('description') or '')}</p>{ans}{edit(n)}{kids_html}</div>")

    b.append(f"<div class=sec-title><h2>Data structure</h2><span class='small mut'>{e(L['dimension'])} › {e(L['theme'])} › "
             f"{e(L['concept'])} · open a {e(L['concept'].lower())} to see its quotes</span></div>")
    if not st.tree and not st.unplaced.get("theme") and not st.unplaced.get("concept"):
        b.append("<div class='card empty'>Nothing coded yet. Click <b>Run stage</b> to start.</div>")
    for d in st.tree:
        b.append(group(d, "dim", "".join(group(t, "theme", "".join(concept(c) for c in t.get("children", []))) for t in d.get("children", []))))
    for t in st.unplaced.get("theme", []):
        b.append(group(t, "theme", "".join(concept(c) for c in t.get("children", []))))
    loose = st.unplaced.get("concept", [])
    if loose:
        b.append(f"<h3>{e(plural(L['concept']))} not yet in a {e(L['theme'].lower())} ({len(loose)})</h3>" + "".join(concept(c) for c in loose))
    return _shell(study, f"Run {run}", "".join(b), "study")


def compare_page(study: Study, params: dict) -> str:
    runs = study.runs() if (study.gos_root / "qls.toml").exists() else []
    chosen = params.get("run", [])
    boxes = "".join(
        f"<label class=row style='margin:0;font-weight:400;font-size:14px;cursor:pointer'><input type=checkbox name=run value='{e(r['id'])}' "
        f"{'checked' if r['id'] in chosen else ''}><span class=grow><b>{e(r['id'])}</b> "
        f"<span class=mut>{e((r.get('intent') or {}).get('research_question', ''))}</span></span></label>" for r in runs)
    b = [f"<div class=head><div><h1>Compare research questions</h1>"
         "<p class=sub>Pick two or more runs on the same transcripts: which passages each question made relevant, "
         "the structures side by side, and the same quote coded differently.</p></div></div>",
         f"<form method=post action='/compare' class=panel><input type=hidden name=token value='{TOKEN}'>"
         f"{boxes or '<div class=empty>No runs yet.</div>'}"
         "<div class=panel-body style='background:var(--sunken)'><div class=form-actions style='margin:0'>"
         "<button class=primary>Compare selected</button></div></div></form>"]
    made = sorted(study.out.glob("compare_*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    if made:
        b.append("<div class=sec-title><h2>Comparisons</h2></div><div class=panel>" + "".join(
            f"<div class=row><span class=grow><a href='/out/{quote(p.name)}'><b>{e(p.stem.replace('compare_', '').replace('_vs_', ' vs '))}</b></a></span>"
            f"<a class='btn outline sm' href='/out/{quote(p.name)}'>Open</a>"
            f"<a class='btn outline sm' href='/out/{quote(p.with_suffix('.xlsx').name)}'>Excel</a></div>" for p in made) + "</div>")
    b.append(_jobs_html("compare"))
    return _shell(study, "Compare", "".join(b), "compare")


def _multipart(ctype: str, body: bytes) -> tuple[dict, list]:
    from email.parser import BytesParser
    from email.policy import HTTP

    msg = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + body)
    fields, files = {}, []
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        fn = part.get_filename()
        data = part.get_payload(decode=True) or b""
        if fn:
            files.append((fn, data))
        elif name:
            fields.setdefault(name, []).append(data.decode("utf-8", "replace"))
    return fields, files


def _prep_and_ingest(root: Path):
    def job(say):
        from .driver import setup
        from .prep import prepare

        st = Study(root)
        rep = prepare(st)
        for x in rep["sources"]:
            say(f"prepared {x['id']}: {x['chars']} chars, speakers {x['speaker_labels']}, redactions {x['redactions']}")
            for w in x.get("warnings", []):
                say(f"  ! {x['id']}: {w}")
        setup(st, say)
    return job


def make_handler(root: Path):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, body: bytes, ctype="text/html; charset=utf-8", code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _redirect(self, to: str):
            self.send_response(303)
            self.send_header("Location", to)
            self.end_headers()

        def _err(self, exc: Exception):
            self._send(page("Error", f"<h1>Error</h1><p class=bad>{e(str(exc))}</p><p><a href='javascript:history.back()'>Back</a></p>").encode(), code=400)

        def _authorised(self) -> bool:
            """HTTP Basic auth when GRQ_PASSWORD is set (any user name)."""
            pw = os.environ.get("GRQ_PASSWORD")
            if not pw:
                return True
            import base64
            import hmac

            h = self.headers.get("Authorization") or ""
            try:
                given = base64.b64decode(h[6:]).decode("utf-8").split(":", 1)[1] if h.startswith("Basic ") else ""
            except Exception:  # noqa: BLE001
                given = ""
            if hmac.compare_digest(given.encode(), pw.encode()):
                return True
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Gioia Coding", charset="UTF-8"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return False

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/healthz":
                return self._send(b"ok", "text/plain")
            if not self._authorised():
                return
            study = Study(root)
            try:
                if u.path == "/":
                    return self._send(home(study).encode())
                if u.path in ("/brand/iimb.png", "/brand/csitm.png"):
                    f = Path(__file__).parent / "assets" / u.path.rsplit("/", 1)[1]
                    return self._send(f.read_bytes(), "image/png")
                if u.path == "/compare":
                    return self._send(compare_page(study, parse_qs(u.query)).encode())
                if u.path.startswith("/run/"):
                    return self._send(run_page(study, unquote(u.path[5:])).encode())
                if u.path.startswith("/file/") and u.path.endswith("/report"):
                    from qls.report import build, to_html

                    run = unquote(u.path[6:-7])
                    return self._send(to_html(build(study.session(run))).encode())
                if u.path.startswith("/out/"):
                    f = (study.out / unquote(u.path[5:])).resolve()
                    if study.out.resolve() not in f.parents or not f.is_file():
                        return self._send(b"not found", "text/plain", 404)
                    ctype = {".html": "text/html; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
                             ".json": "application/json"}.get(f.suffix, "application/octet-stream")
                    return self._send(f.read_bytes(), ctype)
                return self._send(b"not found", "text/plain", 404)
            except Exception as exc:  # noqa: BLE001
                return self._err(exc)

        def do_POST(self):
            u = urlparse(self.path)
            if not self._authorised():
                return
            n = int(self.headers.get("Content-Length") or 0)
            ctype = self.headers.get("Content-Type") or ""
            files = []
            if ctype.startswith("multipart/form-data"):
                form, files = _multipart(ctype, self.rfile.read(n))
            else:
                form = parse_qs(self.rfile.read(n).decode("utf-8"), keep_blank_values=True)
            f = {k: v[0] for k, v in form.items()}
            if f.get("token") != TOKEN:
                return self._send(b"stale page: reload and try again", "text/plain", 403)
            study = Study(root)
            run = f.get("run", "")
            back = f"/run/{quote(run)}" if run else "/"
            try:
                if u.path == "/setup":
                    JOBS.start("setup", "Prepare and ingest", _prep_and_ingest(root))
                elif u.path == "/redact":
                    study.add_redaction(f.get("term", ""), f.get("replacement", ""))
                    if study.sources:
                        JOBS.start("setup", "Hide names and prepare again", _prep_and_ingest(root))
                elif u.path == "/upload":
                    from .prep import read_raw

                    if not files:
                        raise StudyError("Choose at least one file.")
                    added = []
                    for fn, data in files:
                        e_ = study.add_source(fn, data, f.get("kind", "interview"), f.get("participant", "") if len(files) == 1 else "")
                        try:
                            read_raw(study.path(e_["file"]))
                        except Exception as exc:  # noqa: BLE001
                            study.remove_source(e_["id"])
                            raise StudyError(f"{fn}: {exc}") from exc
                        added.append(e_["id"])
                    JOBS.start("setup", "Prepare and ingest " + ", ".join(added), _prep_and_ingest(root))
                elif u.path == "/create":
                    from .driver import create_run

                    rq = f["rq"]
                    existing = [r["id"] for r in study.runs() if r["id"] == rq or r["id"].startswith(rq + "-")]
                    suffix = None if not existing else str(len(existing) + 1)
                    back = f"/run/{quote(create_run(study, rq, suffix, say=lambda m: None))}"
                elif u.path == "/ask":
                    from .driver import create_run

                    back = f"/run/{quote(create_run(study, f['rq'], None, f['question'], say=lambda m: None, stance=f.get('stance', ''), sensitizing_concepts=f.get('sensitizing_concepts', '')))}"
                elif u.path == "/step":
                    from .driver import step

                    JOBS.start(run, f"step {run}", lambda say: say(str(step(Study(root), run, say))))
                elif u.path == "/auto":
                    from .driver import run_auto

                    JOBS.start(run, f"auto {run}", lambda say: run_auto(Study(root), run, say))
                elif u.path == "/export":
                    from .export import export_all

                    JOBS.start(run, f"export {run}", lambda say: [say(f"wrote {p}") for p in export_all(Study(root), run)])
                elif u.path == "/benchmark":
                    from .benchmark import write

                    jm = Study(root).model if f.get("judge") else None
                    JOBS.start(run, f"benchmark {run}", lambda say: say(f"wrote {write(Study(root), run, jm)[0]}"))
                elif u.path == "/probe":
                    from .benchmark import load_reference, probe

                    def job(say):
                        st = Study(root)
                        out = probe(st, run, load_reference(st))
                        say(f"recall: {out.get('recall', {}).get('knows_paper')}; brief-only dims: "
                            + "; ".join(d.get('label', '') for d in out['brief_only'].get('dimensions', [])))
                    JOBS.start(run, f"probe {run}", job)
                elif u.path == "/compare":
                    from .compare import write

                    runs = form.get("run", [])
                    if len(runs) < 2:
                        raise StudyError("Select at least two runs.")
                    JOBS.start("compare", "compare " + " vs ".join(runs), lambda say: say(f"wrote {write(Study(root), runs)[0]}"))
                    back = "/compare"
                else:
                    s = study.session(run, USER)
                    if u.path == "/approve":
                        res = s.approve(f["id"], None, "approved in grq review")
                    elif u.path == "/reject":
                        res = s.reject(f["id"], f["reason"])
                    elif u.path == "/revise":
                        fields = {k: f[k] for k in ("label", "description") if f.get(k) is not None}
                        res = s.revise(f["id"], fields, f["reason"])
                    elif u.path == "/answer":
                        res = s.answer(f["text"])
                    elif u.path == "/resume":
                        res = s.resume("resumed in grq review")
                    else:
                        return self._send(b"not found", "text/plain", 404)
                    if not res.get("ok"):
                        raise StudyError(f"{res.get('error')} {res.get('hint') or ''}")
                return self._redirect(back)
            except Exception as exc:  # noqa: BLE001
                return self._err(exc)

    return H


def serve(root: Path, port: int = 8765, host: str = "127.0.0.1") -> None:
    if host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get("GRQ_PASSWORD"):
        raise StudyError("Set GRQ_PASSWORD before serving on a public address: the page has the transcripts and coding.")
    srv = ThreadingHTTPServer((host, port), make_handler(root))
    print(f"grq review: http://{host}:{port}/  (Ctrl-C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
