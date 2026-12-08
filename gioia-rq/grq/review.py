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


def _form(action: str, fields: dict, button: str, cls: str = "", extra: str = "") -> str:
    hidden = "".join(f"<input type=hidden name={k} value='{e(str(v))}'>" for k, v in {**fields, "token": TOKEN}.items())
    return (f"<form method=post action='{action}' style='display:inline'>{hidden}{extra}"
            f"<button class='{cls}'>{e(button)}</button></form>")


def _reason_form(action: str, fields: dict, button: str, placeholder: str = "reason") -> str:
    hidden = "".join(f"<input type=hidden name={k} value='{e(str(v))}'>" for k, v in {**fields, "token": TOKEN}.items())
    return (f"<details style='display:inline-block'><summary class='btn small'>{e(button)}</summary>"
            f"<form method=post action='{action}' class=card>{hidden}<input type=text name=reason placeholder='{e(placeholder)}' required>"
            f"<button>{e(button)}</button></form></details>")


def _revise_form(fields: dict, label: str, desc: str) -> str:
    hidden = "".join(f"<input type=hidden name={k} value='{e(str(v))}'>" for k, v in {**fields, "token": TOKEN}.items())
    return (f"<details style='display:inline-block'><summary class='btn small'>Revise</summary>"
            f"<form method=post action='/revise' class=card>{hidden}"
            f"<label class=small>Label<input type=text name=label value='{e(label)}'></label>"
            f"<label class=small>Description<textarea name=description rows=2>{e(desc)}</textarea></label>"
            f"<input type=text name=reason placeholder='why (required)' required><button>Save</button></form></details>")


def _jobs_html(key: str | None = None) -> str:
    items = [j for j in JOBS.items if key is None or j["key"] == key][-6:]
    if not items:
        return ""
    rows = []
    for j in reversed(items):
        cls = {"running": "warn", "done": "ok", "failed": "bad"}[j["state"]]
        rows.append(f"<details {'open' if j['state'] == 'running' else ''} class=card><summary><b class={cls}>{e(j['state'])}</b> "
                    f"{e(j['title'])} <span class='small mut'>{e(j['started'])}–{e(j['ended'] or '')}</span></summary>"
                    f"<pre class=small style='white-space:pre-wrap'>{e(chr(10).join(j['log'][-40:]))}</pre></details>")
    refresh = "<meta http-equiv=refresh content=10>" if any(j["state"] == "running" for j in items) else ""
    return refresh + "<h2>Jobs</h2>" + "".join(rows)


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
        info = (f"{r['chars']} chars · speakers {e(', '.join(r['speaker_labels']) or '—')}" if r else "<span class=mut>not prepared</span>")
        warn = "".join(f"<div class='small bad'>! {e(w)}</div>" for w in (r or {}).get("warnings", []))
        rows.append(f"<div class=card><b>{e(s['id'])}</b> <span class=tag>{e(s['kind'])}</span> {e(s['participant'])} "
                    f"<span class='small mut'>{e(s['file'])} · {info}</span>{warn}</div>")
    up = ("<form method=post action='/upload' enctype='multipart/form-data' class=card>"
          f"<input type=hidden name=token value='{TOKEN}'>"
          f"<label class=small>Files (Word, PDF, text, RTF…)<input type=file name=file multiple required accept='{ACCEPT}'></label>"
          "<label class=small>Kind<select name=kind><option value=interview>interview</option>"
          "<option value=observation>observation notes</option></select></label>"
          "<label class=small>Participant (optional, e.g. Doctor 3 (Ortho))<input type=text name=participant></label>"
          "<p><button class=primary>Upload, prepare and ingest</button></p></form>")
    return f"<h2>Sources</h2>{''.join(rows) or '<p class=mut>None yet.</p>'}{up}"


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


def home(study: Study) -> str:
    from .driver import step_state

    runs = {r["id"]: r for r in study.runs()} if (study.gos_root / "qls.toml").exists() else {}
    nav = "<nav class=small><a href='/'>Study</a><a href='/compare'>Compare</a></nav>"
    b = [nav, f"<h1>{e(study.name)}</h1><p class=mut>{len(study.sources)} sources · model {e(study.model)} · "
         f"levels: {e(' › '.join(study.levels[k] for k in ('concept', 'theme', 'dimension')))}</p>"]
    if not runs and not (study.gos_root / "qls.toml").exists():
        b.append("<div class=card>Not set up yet. " + _form("/setup", {}, "Prepare and ingest sources", "primary") + "</div>")
    b.append(_sources_html(study))
    b.append("<h2>Research questions</h2>")
    for rq in study.research_questions():
        mine = [r for r in runs if r == rq.id or r.startswith(rq.id + "-")]
        cards = []
        for rid in mine:
            try:
                s = study.session(rid)
                stt = s.status()
                st = step_state(study, rid)
                cnt = stt["objects"]
                stage = stt["stage"]["id"] if stt.get("stage") else "—"
                cards.append(
                    f"<div class=card><a href='/run/{quote(rid)}'><b>{e(rid)}</b></a> <span class=tag>{e(stt['status'])}</span> "
                    f"<span class=tag>stage {e(stage)}{' ✓' if stage in st['done'] else ''}</span> "
                    f"<span class='small mut'>{cnt.get('dimension', 0)} dim · {cnt.get('theme', 0)} themes · "
                    f"{cnt.get('concept', 0)} concepts · {cnt.get('quote', 0)} quotes</span></div>")
            except Exception as exc:  # noqa: BLE001
                cards.append(f"<div class=card><b>{e(rid)}</b> <span class=bad>{e(str(exc))}</span></div>")
        actions = _form("/create", {"rq": rq.id}, "Create run" if not mine else "Create another run (reliability)")
        b.append(f"<div class=card><span class=tag>{e(rq.id)}</span> <b>{e(rq.question)}</b>"
                 f"<p class='small mut'>{e(rq.sensitizing_concepts or study.base_context.get('sensitizing_concepts', ''))}</p>"
                 f"{''.join(cards)}<p>{actions}</p></div>")
    b.append("<h2>Ask a new research question</h2><form method=post action='/ask' class=card>"
             f"<input type=hidden name=token value='{TOKEN}'>"
             "<label class=small>Short id (letters, digits, -)<input type=text name=rq required pattern='[A-Za-z0-9_-]{1,40}'></label>"
             "<label class=small>Research question<textarea name=question rows=2 required></textarea></label>"
             "<label class=small>Stance (optional)<input type=text name=stance></label>"
             "<label class=small>Sensitizing concepts (optional)<input type=text name=sensitizing_concepts></label>"
             "<p><button class=primary>Create run for this question</button></p></form>")
    b.append(_jobs_html())
    return page(f"{study.name}", "".join(b))


def run_page(study: Study, run: str) -> str:
    from .driver import step_state
    from .extract import load

    s = study.session(run)
    stt = s.status()
    r = s.run
    L = study.levels
    stage = stt["stage"]["id"] if stt.get("stage") else None
    done = stage in step_state(study, run)["done"]
    nav = f"<nav class=small><a href='/'>Study</a><a href='/compare'>Compare</a><a href='/file/{quote(run)}/report'>qls report</a></nav>"
    b = [nav, f"<h1>Run {e(run)}</h1><p><b>{e(r['intent'].get('research_question', ''))}</b></p>",
         f"<p><span class=tag>{e(r['status'])}</span> <span class=tag>stage {e(str(stage))}: "
         f"{e(stt['stage']['title'] if stt.get('stage') else '')}{' (done, awaiting your review)' if done else ''}</span> "
         f"<span class='small mut'>{', '.join(f'{k} {v}' for k, v in stt['objects'].items())}</span></p>"]

    acts = []
    if r["status"] == "waiting":
        acts.append(_form("/resume", {"run": run}, "Resume (let the agent continue)", "primary"))
    else:
        label = "Move to next stage and run it" if done else f"Run stage '{stage}'"
        acts.append(_form("/step", {"run": run}, label, "primary"))
        acts.append(_form("/auto", {"run": run}, "Run all remaining stages automatically (approve all)"))
    acts.append(_form("/export", {"run": run}, "Export (Excel, figure, MAXQDA, report)"))
    if study.cfg.get("reference"):
        acts.append(_form("/benchmark", {"run": run}, "Benchmark vs paper"))
        acts.append(_form("/benchmark", {"run": run, "judge": "1"}, "Benchmark + judged match"))
        acts.append(_form("/probe", {"run": run}, "Probe model priors"))
    b.append("<p>" + " ".join(acts) + "</p>")
    outs = sorted((study.out / run).glob("*")) if (study.out / run).exists() else []
    outs += sorted(study.out.glob(f"benchmark_{run}.html"))
    if outs:
        b.append("<p class=small>Outputs: " + " · ".join(f"<a href='/out/{quote(str(p.relative_to(study.out)))}'>{e(p.name)}</a>" for p in outs) + "</p>")
    b.append(_jobs_html(run))

    evs = s.L.events(run)
    last = max([x["seq"] for x in evs if x["action"] in ("resume", "setup", "stage")] or [0])
    cps = [x for x in evs if x["action"] == "checkpoint" and x["seq"] > last]
    if cps or r["status"] == "waiting":
        b.append("<h2>Checkpoint</h2>")
        for c in cps:
            qs = "".join(f"<li>{e(q)}</li>" for q in c["params"].get("questions") or [])
            b.append(f"<div class=card><b>#{c['seq']} {e(c['actor'])}</b>: {e(c['params']['summary'])}<ul>{qs}</ul></div>")
        b.append("<form method=post action='/answer' class=card>"
                 f"<input type=hidden name=token value='{TOKEN}'><input type=hidden name=run value='{e(run)}'>"
                 "<label class=small>Answer the questions or give direction (the agent reads it with feedback())"
                 "<textarea name=text rows=3 required></textarea></label><button>Send answer</button></form>")

    props = [x for x in s.codebook()["entries"] if x["status"] == "proposed"]
    if props:
        b.append("<h2>Codebook proposals</h2>")
        rows = [[f"<b>{e(x['id'])}</b> {e(x['label'])}", e(x.get("definition") or ""),
                 e(" / ".join(v for v in (x.get("use_when"), x.get("not_when")) if v)),
                 _form("/approve", {"run": run, "id": x["id"]}, "Approve") + " " + _reason_form("/reject", {"run": run, "id": x["id"]}, "Reject")]
                for x in props]
        b.append(table(["Proposal", "Definition", "Use when / not when", ""], rows))

    unc = [m for m in s.memos()["memos"] if m["kind"] in ("uncertainty", "negative-case")]
    if unc:
        b.append(f"<h2>Uncertainty and negative cases ({len(unc)})</h2><ul>" + "".join(
            f"<li><b>{e(m['id'])}</b> <span class='small mut'>{e(m['kind'])} · about {e(', '.join(m['about']))}</span><br>{e(m['text'])}</li>"
            for m in unc) + "</ul>")

    st = load(study, run)
    quotes: dict[str, list] = {}
    for row in st.rows:
        quotes.setdefault(row.concept_id, []).append(row)

    def concept(c):
        qs = "".join(f"<blockquote class=q>“{e(q.text)}”<br><span class='small mut'>{e(q.participant)} · {e(q.segment)} · {e(q.reason)}</span></blockquote>"
                     for q in quotes.get(c["id"], []))
        return (f"<details class=card><summary><span class=c><b>{e(c['id'])}</b> {e(c.get('label') or '')}</span> "
                f"<span class='small mut'>{len(quotes.get(c['id'], []))} quotes</span></summary>"
                f"<p class='small mut'>{e(c.get('description') or '')}</p>{qs}"
                f"<p>{_revise_form({'run': run, 'id': c['id']}, c.get('label') or '', c.get('description') or '')} "
                f"{_reason_form('/reject', {'run': run, 'id': c['id']}, 'Reject')}</p></details>")

    def group(n, cls, kids_html):
        ans = "".join(f"<p class=small><b>Answers the question:</b> {e(a)}</p>" for a in n.get("answers") or [])
        return (f"<div class=card><span class={cls}><b>{e(n['id'])}</b> {e(n.get('label') or '')}</span>"
                f"<p class='small mut'>{e(n.get('description') or '')}</p>{ans}"
                f"<p>{_revise_form({'run': run, 'id': n['id']}, n.get('label') or '', n.get('description') or '')} "
                f"{_reason_form('/reject', {'run': run, 'id': n['id']}, 'Reject')}</p>{kids_html}</div>")

    b.append(f"<h2>Data structure</h2><p class='small mut'>{e(L['dimension'])} › {e(L['theme'])} › {e(L['concept'])}; "
             "open a concept for its quotes. Revise and Reject are recorded with your reason in the run's log.</p>")
    for d in st.tree:
        b.append(group(d, "d", "".join(group(t, "t", "".join(concept(c) for c in t.get("children", []))) for t in d.get("children", []))))
    for t in st.unplaced.get("theme", []):
        b.append(group(t, "t", "".join(concept(c) for c in t.get("children", []))))
    loose = st.unplaced.get("concept", [])
    if loose:
        b.append(f"<h3>{e(plural(L['concept']))} not yet in a {e(L['theme'].lower())} ({len(loose)})</h3>" + "".join(concept(c) for c in loose))
    return page(f"Run {run}", "".join(b))


def compare_page(study: Study, params: dict) -> str:
    runs = [r["id"] for r in study.runs()]
    chosen = params.get("run", [])
    nav = "<nav class=small><a href='/'>Study</a><a href='/compare'>Compare</a></nav>"
    boxes = "".join(f"<label style='margin-right:14px'><input type=checkbox name=run value='{e(r)}' {'checked' if r in chosen else ''}> {e(r)}</label>"
                    for r in runs)
    b = [nav, "<h1>Compare research questions</h1>",
         f"<form method=post action='/compare' class=card><input type=hidden name=token value='{TOKEN}'>{boxes}"
         "<p><button class=primary>Compare selected runs</button></p></form>"]
    made = sorted(study.out.glob("compare_*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    if made:
        b.append("<h2>Comparisons</h2><ul>" + "".join(
            f"<li><a href='/out/{quote(p.name)}'>{e(p.name)}</a> · <a href='/out/{quote(p.with_suffix('.xlsx').name)}'>xlsx</a></li>" for p in made) + "</ul>")
    b.append(_jobs_html("compare"))
    return page("Compare", "".join(b))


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

        def do_GET(self):
            u = urlparse(self.path)
            study = Study(root)
            try:
                if u.path == "/":
                    return self._send(home(study).encode())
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


def serve(root: Path, port: int = 8765) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(root))
    print(f"grq review: http://127.0.0.1:{port}/  (Ctrl-C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
