"""End-to-end test of grq on a tiny synthetic study, with the analysis written directly through qls
(no model calls). Needs a TypeDB server (skipped otherwise)."""

from __future__ import annotations

import json
import secrets
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from xml.etree import ElementTree as ET

import pytest
import yaml

ENT = "‏Me: Can you tell me about yourself?\n‏Doctor: I am an ENT surgeon at Lakeview for two years.\n" \
      "Me: How do you find the EMR?\nDoctor: It makes life easier because we can get the patients' records in emergency.\n" \
      "Me: Do you type yourself?\nDictor: No, the assistant types. A doctor can't type and talk to the patient together.\n" \
      "Me:And the patients?\nDoctor:Patients feel the doctor is doing clerical work when I look at the screen.\n"
IM = "Me: What are your views on EMR?\nDoctor: Records are easy to retrieve, many patients do not bring files.\n" \
     "Me: Are you using it?\nDoctor: No, the staff enter the data, I write by hand for thirty years.\n" \
     "Me: Why by hand?\nDoctor: Writing while talking is my practice, it does not distract me at all.\n"
OBS = "Doctor writes the prescription by hand while the assistant types into the EMR.\n\n" \
      "Patient waits; the doctor never looks at the screen during the consultation."


def _docx(path, text):
    body = "".join(f"<w:p><w:r><w:t xml:space='preserve'>{line}</w:t></w:r></w:p>" for line in text.split("\n"))
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?><w:document "
           "xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'><w:body>" + body + "</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    from qls.graph import Graph

    try:
        Graph().driver.databases.all()
    except Exception:
        pytest.skip("TypeDB not reachable")
    from grq.driver import create_run, setup
    from grq.prep import prepare
    from grq.study import Study

    root = tmp_path_factory.mktemp("study")
    (root / "raw").mkdir()
    _docx(root / "raw" / "ENT.docx", ENT)
    (root / "raw" / "IM.txt").write_text(IM, encoding="utf-8")
    (root / "raw" / "obs.txt").write_text(OBS, encoding="utf-8")
    (root / "reference.yaml").write_text(yaml.safe_dump({
        "source": "test reference", "citation": "Test (2021).", "research_question": "power",
        "rows": [
            {"evidence": "A doctor can't type and talk to the patient together", "code": "Cannot type and talk",
             "category": "IT disrupts rapport", "theme": "Challenge of IT in practice"},
            {"evidence": "Hospital industry is driven by doctors", "code": "Doctors drive healthcare",
             "category": "Doctors dominate", "theme": "Doctors' powerful status"},
        ]}), encoding="utf-8")
    name = "grqtest" + secrets.token_hex(3)
    (root / "study.yaml").write_text(yaml.safe_dump({
        "name": name, "calibration": 1,
        "levels": {"concept": "Code", "theme": "Category", "dimension": "Theme"},
        "speakers": {"interviewer": ["Me"], "aliases": {"Dictor": "Doctor"}},
        "redact": {"Lakeview": "[Hospital A]"},
        "sources": [{"id": "ENT", "file": "raw/ENT.docx", "participant": "Doctor 1"},
                    {"id": "IM", "file": "raw/IM.txt", "participant": "Doctor 2"},
                    {"id": "OBS", "file": "raw/obs.txt", "kind": "observation", "participant": "Shadowing"}],
        "context": {"study_context": "A hospital that implemented EMR."},
        "research_questions": [{"id": "rq-a", "question": "How does EMR affect doctors' status?"},
                               {"id": "rq-b", "question": "How does EMR change clinical workflow?"}],
        "reference": "reference.yaml"}), encoding="utf-8")
    st = Study(root)
    rep = prepare(st)
    setup(st, say=lambda m: None)
    for rq in ("rq-a", "rq-b"):
        create_run(st, rq, say=lambda m: None)
    _populate(st, "rq-a", [
        ("Typing breaks rapport", "ENT", "A doctor can't type and talk to the patient together", "Patient sees clerical work",
         "ENT", "Patients feel the doctor is doing clerical work"),
        ("Hand writing is habit", "IM", "I write by hand for thirty years", "Writing does not distract",
         "IM", "Writing while talking is my practice"),
    ], "Doctors' standing in the consultation")
    _populate(st, "rq-b", [
        ("Records in emergency", "ENT", "we can get the patients' records in emergency", "Files not brought",
         "IM", "many patients do not bring files"),
        ("Staff enter data", "IM", "the staff enter the data", "Assistant types", "ENT", "the assistant types"),
    ], "Information access and delegated work")
    yield st, rep
    for rq in ("rq-a", "rq-b"):
        try:
            st.project.drop_run(rq)
        except Exception:
            pass


def _populate(st, run, pairs, dim_label):
    """Two themes of two concepts each, one dimension: as an agent, with the researcher moving stages."""
    agent = st.session(run, "agent:test")
    human = st.session(run, "human:tester")
    themes = []
    for c1, s1, q1, c2, s2, q2 in pairs:
        ids = []
        for label, src, quote in ((c1, s1, q1), (c2, s2, q2)):
            r = agent.act("add_concept", label=label, description=f"{label}.",
                          quotes=[{"text": quote, "reason": "says so", "source": src}])
            assert r.get("ok"), r
            ids.append(r["id"])
        themes.append((f"Theme of {c1}", ids))
    assert human.set_stage("themes", "test").get("ok")
    tids = []
    for label, ids in themes:
        r = agent.act("add_theme", label=label, description="d", concepts=[{"id": i, "reason": "fits"} for i in ids])
        assert r.get("ok"), r
        tids.append(r["id"])
    assert human.set_stage("dimensions", "test").get("ok")
    r = agent.act("add_dimension", label=dim_label, description="d", themes=[{"id": t, "reason": "fits"} for t in tids],
                  answers="It answers the question.")
    assert r.get("ok"), r


def test_prep(study):
    st, rep = study
    by = {s["id"]: s for s in rep["sources"]}
    assert by["ENT"]["invisible_chars_removed"] == 2
    assert by["ENT"]["speaker_changes"]["Dictor -> Doctor"] == 1
    assert by["ENT"]["redactions"] == {"Lakeview": 1}
    text = (st.prepared / "ENT.txt").read_text()
    assert "Lakeview" not in text and "[Hospital A]" in text and "Doctor: Patients feel" in text
    assert (st.prepared / "OBS.txt").read_text().startswith("Observation: Doctor writes")


def test_ingest_roles(study):
    st, _ = study
    src = st.project.ledger.source("ENT")
    roles = {u["speaker"]: u["role"] for u in src["units"] if u["kind"] == "turn"}
    assert roles["Interviewer"] == "interviewer" and roles["Doctor"] == "informant"
    obs = st.project.ledger.source("OBS")
    assert any(u["kind"] == "segment" and u["speaker"] == "Observation" for u in obs["units"])


def test_intent_differs_and_notes_observations(study):
    st, _ = study
    a, b = (st.session(r).run["intent"] for r in ("rq-a", "rq-b"))
    assert a["research_question"] != b["research_question"]
    assert "Observation" in a["study_context"]


def test_extract(study):
    from grq.extract import load

    st, _ = study
    s = load(st, "rq-a")
    assert len(s.rows) == 4 and len(s.tree) == 1
    r = next(x for x in s.rows if x.concept == "Typing breaks rapport")
    assert r.theme and r.dimension == "Doctors' standing in the consultation" and r.answers_rq
    text = st.project.ledger.source("ENT")["text"]
    assert text[r.start:r.end] == r.text


def test_compare(study):
    from grq.compare import build, write

    st, _ = study
    c = build(st, ["rq-a", "rq-b"])
    assert c["pairwise"] and c["pairwise"][0]["selection"]["jaccard"] is not None
    assert c["only"]["rq-a"] and c["only"]["rq-b"]
    h, x = write(st, ["rq-a", "rq-b"])
    assert "Same passage, different coding" in h.read_text() and x.exists()


def test_exports(study):
    from grq.export import export_all

    st, _ = study
    paths = {p.suffix: p for p in export_all(st, "rq-a", ["xlsx", "svg", "png", "qdpx", "html", "site"])}
    from openpyxl import load_workbook

    wb = load_workbook(paths[".xlsx"])
    assert wb["Data structure"]["C1"].value == "Code" and wb["Data structure"].max_row == 5
    assert "Doctors' standing" in paths[".svg"].read_text() and "Categories" in paths[".svg"].read_text()
    assert paths[".png"].stat().st_size > 5000
    with zipfile.ZipFile(paths[".qdpx"]) as z:
        qde = ET.fromstring(z.read("project.qde"))
        ns = {"q": "urn:QDA-XML:project:1.0"}
        sels = qde.findall(".//q:PlainTextSelection", ns)
        assert len(sels) == 4
        for src in qde.findall(".//q:TextSource", ns):
            body = z.read("Sources/" + src.get("plainTextPath").split("//")[1]).decode()
            for sel in src.findall("q:PlainTextSelection", ns):
                assert body[int(sel.get("startPosition")):int(sel.get("endPosition"))].strip()


def test_benchmark_without_model(study):
    from grq.benchmark import build

    st, _ = study
    b = build(st, "rq-a")
    es = b["evidence_summary"]
    assert es["distinct_quotes"] == 2 and es["located_quotes"] == 1 and es["coded_passages"] == 1
    assert set(b["lexical"]) == {"code", "category", "theme"}


def test_review_pages_and_actions(study):
    from grq import review

    st, _ = study
    srv = ThreadingHTTPServer(("127.0.0.1", 0), review.make_handler(st.root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        for path in ("/", "/run/rq-a", "/compare", "/file/rq-a/report"):
            assert urllib.request.urlopen(base + path).status == 200
        page = urllib.request.urlopen(base + "/run/rq-a").read().decode()
        assert "Typing breaks rapport" in page and "Revise" in page

        def post(path, data):
            req = urllib.request.Request(base + path, data=urllib.parse.urlencode(data).encode(), method="POST")
            try:
                return urllib.request.urlopen(req).status
            except urllib.error.HTTPError as exc:
                return exc.code

        assert post("/answer", {"run": "rq-a", "text": "hi", "token": "wrong"}) == 403
        assert post("/answer", {"run": "rq-a", "text": "Keep concepts close to their words.", "token": review.TOKEN}) == 200
        cid = next(r.concept_id for r in __import__("grq.extract", fromlist=["load"]).load(st, "rq-a").rows)
        assert post("/revise", {"run": "rq-a", "id": cid, "label": "Typing at the desk breaks rapport",
                                "description": "Typing and talking clash.", "reason": "closer to their words",
                                "token": review.TOKEN}) == 200
        evs = st.project.ledger.events("rq-a")
        assert any(e["action"] == "answer" for e in evs) and any(e["action"] == "revise" for e in evs)
    finally:
        srv.shutdown()


def test_step_waits_at_checkpoint(study):
    from grq.driver import step

    st, _ = study
    agent = st.session("rq-b", "agent:test")
    assert agent.checkpoint("test", ["ok?"]).get("ok")
    assert step(st, "rq-b")["state"] == "waiting"
    st.session("rq-b", "human:tester").resume("test")


def test_extra_research_question(study):
    st, _ = study
    rq = st.add_research_question("rq-c", "What do doctors expect from vendors?", stance="IS researchers")
    assert rq.question.startswith("What do") and any(r.id == "rq-c" for r in st.research_questions())
    with pytest.raises(Exception):
        st.add_research_question("rq-c", "dup")


def test_upload_messy_files(study):
    """Uploads through the review page: utf-16 text with bold labels and timestamps, Q/A labels, and an
    unknown interviewer name. Each ends up with an interviewer and an informant."""
    import time

    from grq import review
    from grq.study import Study

    st, _ = study
    files = {
        "Dr Rao interview.txt": "﻿**Interviewer:** How long here?\n[00:01:02] **Dr Rao:** Twenty years.\n"
                                "**Interviewer:** And the EMR?\n[00:02:10] **Dr Rao:** It is slow, I dictate instead.\n",
        "qa.md": "Q: What is your role?\nA: Surgeon at Lakeview.\nQ: Do you type?\nA: No, my assistant does.\n",
        "ravi.txt": "Ravi: Why do you avoid it?\nMeena: It takes time.\nRavi: How so?\nMeena: Typing while talking is hard.\n"
                    "Ravi: And patients?\nMeena: They feel ignored.\n",
    }
    srv = ThreadingHTTPServer(("127.0.0.1", 0), review.make_handler(st.root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        for name, text in files.items():
            data = text.encode("utf-16") if name.startswith("Dr") else text.encode()
            b = "----grqtest"
            body = (f"--{b}\r\nContent-Disposition: form-data; name=\"token\"\r\n\r\n{review.TOKEN}\r\n"
                    f"--{b}\r\nContent-Disposition: form-data; name=\"kind\"\r\n\r\ninterview\r\n"
                    f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                    f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
            req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/upload", data=body, method="POST",
                                         headers={"Content-Type": f"multipart/form-data; boundary={b}"})
            assert urllib.request.urlopen(req).status == 200
            for _ in range(100):
                if not review.JOBS.busy("setup"):
                    break
                time.sleep(0.1)
            assert review.JOBS.items[-1]["state"] == "done", review.JOBS.items[-1]["log"]
    finally:
        srv.shutdown()
    st2 = Study(st.root)
    ids = {s["id"] for s in st2.sources}
    assert {"Dr-Rao-interview", "qa", "ravi"} <= ids
    for sid, informant in (("Dr-Rao-interview", "Dr Rao"), ("qa", "A"), ("ravi", "Meena")):
        roles = {u["speaker"]: u["role"] for u in st2.project.ledger.source(sid)["units"] if u["kind"] == "turn"}
        assert roles.get("Interviewer") == "interviewer" and roles.get(informant) == "informant", (sid, roles)
    assert "Lakeview" not in (st2.prepared / "qa.txt").read_text()


def test_health_and_names_to_hide(study):
    from grq import review
    from grq.study import Study

    st, _ = study
    srv = ThreadingHTTPServer(("127.0.0.1", 0), review.make_handler(st.root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert urllib.request.urlopen(base + "/healthz").status == 200
        data = urllib.parse.urlencode({"term": "Meena", "replacement": "[Doctor M]", "token": review.TOKEN}).encode()
        assert urllib.request.urlopen(urllib.request.Request(base + "/redact", data=data, method="POST")).status == 200
    finally:
        srv.shutdown()
    assert Study(st.root).redact_terms["Meena"] == "[Doctor M]"


class _FakeGemini:
    """Stands in for google.genai.Client: replays a script of tool calls, then a final message."""

    def __init__(self, script):
        from google.genai import types

        self.types, self.script, self.seen = types, list(script), []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        t = self.types
        self.seen.append(contents[-1])
        step = self.script.pop(0)
        if isinstance(step, str):
            parts = [t.Part.from_text(text=step)]
        else:
            parts = [t.Part(function_call=t.FunctionCall(name=n, args=a)) for n, a in step]
        return t.GenerateContentResponse(candidates=[t.Candidate(content=t.Content(role="model", parts=parts))])


def test_gemini_agent_codes_through_qls_tools(study, capsys):
    import asyncio
    import sys as _sys

    from grq.driver import create_run
    from grq.gemini_agent import run

    st, _ = study
    rid = create_run(st, "rq-a", "gem", say=lambda m: None)
    mcp = {"mcpServers": {"qls": {"command": _sys.executable, "args": ["-m", "qls", "mcp", "--project", str(st.gos_root),
                                                                       "--run", rid, "--actor", "agent:gemini-test"],
                                  "env": {"QLS_SESSION": "gemini-test"}}}}
    fake = _FakeGemini([
        [("list_sources", {})],
        [("add_concept", {"label": "Typing splits attention", "description": "Typing and talking clash.",
                          "quotes": [{"text": "A doctor can't type and talk to the patient together", "reason": "says so",
                                      "source": "ENT"}]})],
        "Coded one concept.",
    ])
    res = asyncio.run(run("Code ENT.", mcp, "gemini-2.5-pro", 10, client=fake))
    assert res["subtype"] == "success" and res["num_turns"] == 3 and res["result"] == "Coded one concept."
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert lines[0]["subtype"] == "init" and "mcp__qls__add_concept" in lines[0]["tools"]
    outs = [x["tool_result"]["output"] for x in lines if x.get("type") == "user"]
    assert "ENT" in outs[0] and '"ok": true' in outs[1].replace("'", '"').lower().replace(": true", ": true")
    assert st.session(rid).status()["objects"].get("concept") == 1
    st.project.drop_run(rid)


def test_gemini_provider_settings(study, monkeypatch):
    from grq.study import Study

    st, _ = study
    monkeypatch.setenv("GRQ_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    s = Study(st.root)
    assert s.model.startswith("gemini")
    with pytest.raises(Exception, match="GEMINI_API_KEY"):
        s.use_provider()
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    s.use_provider()
    import os as _os

    assert _os.environ["QLS_CLAUDE"].endswith("grq-gemini-agent")
    monkeypatch.delenv("QLS_CLAUDE")
