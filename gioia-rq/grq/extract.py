"""Read a run's Gioia structure out of qls as flat rows (one per quote) plus the tree.

Built on qls.report.build (which reads the TypeDB graph through a Session), with each quote's
segment and character offsets added so runs can be compared on the same segments and exported
to QDA software.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .study import Study


@dataclass
class Row:
    run: str
    concept_id: str
    concept: str
    concept_desc: str = ""
    theme_id: str = ""
    theme: str = ""
    theme_desc: str = ""
    dimension_id: str = ""
    dimension: str = ""
    dimension_desc: str = ""
    answers_rq: str = ""
    quote_id: str = ""
    source: str = ""
    participant: str = ""
    kind: str = ""
    segment: str = ""
    start: int = 0
    end: int = 0
    text: str = ""
    reason: str = ""
    question: str = ""

    def dict(self) -> dict:
        return asdict(self)


@dataclass
class Structure:
    run: str
    intent: dict
    status: str
    stage: str | None
    tree: list[dict]
    unplaced: dict
    rows: list[Row] = field(default_factory=list)
    memos: list[dict] = field(default_factory=list)
    codebook: list[dict] = field(default_factory=list)
    counts: dict = field(default_factory=dict)

    @property
    def segments(self) -> set[str]:
        return {r.segment for r in self.rows if r.segment}


def _concepts(node: dict, theme: dict | None, dim: dict | None):
    if "quotes" in node:
        yield node, theme, dim
        return
    for c in node.get("children", []):
        if node["type"] == "dimension":
            yield from _concepts(c, c, node)
        else:
            yield from _concepts(c, theme or node, dim)


def load(study: Study, run: str) -> Structure:
    from qls.report import build

    s = study.session(run)
    rep = build(s)
    st = Structure(run=run, intent=rep["intent"], status=rep["status"], stage=s.stage(), tree=rep["tree"],
                   unplaced=rep["unplaced"], memos=rep["memos"], codebook=rep["codebook"], counts=rep["counts"])
    leaves = [x for d in rep["tree"] for x in _concepts(d, None, d)]
    for t in rep["unplaced"].get("theme", []):
        leaves += [x for x in _concepts(t, t, None)]
    leaves += [(c, None, None) for c in rep["unplaced"].get("concept", [])]
    seen = set()
    for c, t, d in leaves:
        if c["id"] in seen:
            continue
        seen.add(c["id"])
        for q in c.get("quotes", []):
            info = s._quote_info(q["quote"])
            sid = info.get("source", q.get("source", ""))
            st.rows.append(Row(
                run=run, concept_id=c["id"], concept=c.get("label") or "", concept_desc=c.get("description") or "",
                theme_id=(t or {}).get("id", ""), theme=(t or {}).get("label") or "", theme_desc=(t or {}).get("description") or "",
                dimension_id=(d or {}).get("id", ""), dimension=(d or {}).get("label") or "",
                dimension_desc=(d or {}).get("description") or "", answers_rq=" ".join((d or {}).get("answers") or []),
                quote_id=q["quote"], source=sid, participant=study.participant(sid), kind=study.source_kind(sid),
                segment=info.get("unit", ""), start=info.get("start", 0), end=info.get("end", 0),
                text=info.get("text", q.get("text") or ""), reason=q.get("reason") or "", question=info.get("question") or ""))
    return st


def corpus_segments(study: Study, run: str) -> dict[str, dict]:
    """All quotable segments of the sources pinned in a run: id -> {source, text, question}."""
    s = study.session(run)
    out = {}
    for sid, v in s.run["config"]["sources"].items():
        src = s.L.source(sid, v)
        for u in src["units"]:
            if u["kind"] == "segment":
                out[u["id"]] = {"source": sid, "text": src["text"][u["start"]:u["end"]], "question": u.get("question") or "",
                                "start": u["start"], "end": u["end"]}
    return out


def source_texts(study: Study, run: str) -> dict[str, str]:
    s = study.session(run)
    return {sid: s.L.source(sid, v)["text"] for sid, v in s.run["config"]["sources"].items()}
