"""A study folder: study.yaml, raw files, prepared text, the qls project, outputs.

    study.yaml      sources, speaker labels, redactions, level names, research questions
    raw/            transcripts and observation notes as received
    prepared/       cleaned, anonymised text that qls ingests (the only text a model sees)
    gos/            the qls project (ledger, runs, logs)
    out/            exports, comparisons, benchmarks, probes
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_LEVELS = {"concept": "1st-order concept", "theme": "2nd-order theme", "dimension": "Aggregate dimension"}

OBSERVATION_NOTE = (
    "Sources whose speaker is 'Observation' are the researcher's own field notes (shadowing, running "
    "commentary), not informants' words. Quote them as contextual evidence of practice; do not treat them "
    "as an informant's view, and name a concept in the informant's voice only from informant quotes."
)

RUN_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")


class StudyError(Exception):
    pass


@dataclass
class ResearchQuestion:
    id: str
    question: str
    stance: str = ""
    prior_research: str = ""
    sensitizing_concepts: str = ""
    study_context: str = ""

    def intent(self, base: dict, has_observations: bool) -> dict:
        ctx = self.study_context or base.get("study_context", "")
        if has_observations:
            ctx = f"{ctx} {OBSERVATION_NOTE}".strip()
        out = {
            "research_question": self.question,
            "method": "gioia",
            "stance": self.stance or base.get("stance", ""),
            "prior_research": self.prior_research or base.get("prior_research", ""),
            "sensitizing_concepts": self.sensitizing_concepts or base.get("sensitizing_concepts", ""),
            "study_context": ctx,
        }
        return {k: " ".join(str(v).split()) for k, v in out.items() if v}


class Study:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        f = self.root / "study.yaml"
        if not f.exists():
            raise StudyError(f"No study.yaml in {self.root}")
        self.cfg = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        self.name = self.cfg.get("name") or self.root.name
        self.levels = {**DEFAULT_LEVELS, **(self.cfg.get("levels") or {})}
        # claude (Claude Code) or gemini (grq-gemini-agent); GRQ_PROVIDER overrides study.yaml
        self.provider = (os.environ.get("GRQ_PROVIDER") or self.cfg.get("provider") or "claude").lower()
        if self.provider not in ("claude", "gemini"):
            raise StudyError(f"provider must be claude or gemini, not {self.provider!r}")
        self.model = os.environ.get("GRQ_MODEL") or self.cfg.get("model", "opus")
        if self.provider == "gemini" and not str(self.model).startswith("gemini"):
            self.model = os.environ.get("GRQ_GEMINI_MODEL") or "gemini-2.5-pro"
        self.calibration = int(self.cfg.get("calibration", 1))
        self.seed = int(self.cfg.get("seed", 1))
        self.sources = list(self.cfg.get("sources") or [])
        if self.extra_sources_file.exists():
            self.sources += yaml.safe_load(self.extra_sources_file.read_text(encoding="utf-8")) or []
        for s in self.sources:
            s.setdefault("kind", "interview")
            s.setdefault("participant", s["id"])
        self._project = None

    # -- paths ---------------------------------------------------------------

    @property
    def prepared(self) -> Path:
        return self.root / "prepared"

    @property
    def gos_root(self) -> Path:
        return self.root / "gos"

    @property
    def out(self) -> Path:
        p = self.root / "out"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def extra_sources_file(self) -> Path:
        return self.root / "gos" / "grq" / "extra_sources.yaml"

    def add_source(self, filename: str, data: bytes, kind: str = "interview", participant: str = "") -> dict:
        """Save an uploaded file to raw/ and register it as a source (kept out of study.yaml)."""
        if kind not in ("interview", "observation"):
            raise StudyError(f"kind must be interview or observation, not {kind!r}")
        name = Path(filename).name
        stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(name).stem).strip("-")[:30] or "source"
        ids = {s["id"] for s in self.sources}
        sid, i = stem, 2
        while sid in ids:
            sid, i = f"{stem}-{i}", i + 1
        raw = self.root / "raw"
        raw.mkdir(exist_ok=True)
        dest = raw / (sid + Path(name).suffix.lower())
        dest.write_bytes(data)
        entry = {"id": sid, "file": f"raw/{dest.name}", "kind": kind, "participant": participant.strip() or sid}
        extra = (yaml.safe_load(self.extra_sources_file.read_text(encoding="utf-8")) or []) if self.extra_sources_file.exists() else []
        self.extra_sources_file.parent.mkdir(parents=True, exist_ok=True)
        self.extra_sources_file.write_text(yaml.safe_dump(extra + [entry], allow_unicode=True), encoding="utf-8")
        self.sources.append(dict(entry))
        return entry

    @property
    def extra_redact_file(self) -> Path:
        return self.root / "gos" / "grq" / "extra_redact.yaml"

    @property
    def redact_terms(self) -> dict[str, str]:
        """study.yaml `redact` plus names added on the review page."""
        terms = {str(k): str(v) for k, v in (self.cfg.get("redact") or {}).items()}
        if self.extra_redact_file.exists():
            terms.update({str(k): str(v) for k, v in (yaml.safe_load(self.extra_redact_file.read_text(encoding="utf-8")) or {}).items()})
        return terms

    def add_redaction(self, term: str, replacement: str) -> None:
        term = term.strip()
        if len(term) < 2:
            raise StudyError("Name to hide must be at least 2 characters.")
        extra = (yaml.safe_load(self.extra_redact_file.read_text(encoding="utf-8")) or {}) if self.extra_redact_file.exists() else {}
        extra[term] = replacement.strip() or "[redacted]"
        self.extra_redact_file.parent.mkdir(parents=True, exist_ok=True)
        self.extra_redact_file.write_text(yaml.safe_dump(extra, allow_unicode=True), encoding="utf-8")

    def use_provider(self) -> None:
        """Point qls's agent sessions at the right program: Claude Code, or the Gemini adapter."""
        if self.provider != "gemini":
            return
        agent = shutil.which("grq-gemini-agent") or str(Path(sys.executable).with_name("grq-gemini-agent"))
        if not Path(agent).exists():
            raise StudyError("grq-gemini-agent not found: reinstall gioia-rq.")
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            raise StudyError("Set GEMINI_API_KEY to code with Gemini.")
        os.environ["QLS_CLAUDE"] = agent

    def remove_source(self, sid: str) -> None:
        """Undo add_source (only uploaded sources; study.yaml is never edited)."""
        extra = yaml.safe_load(self.extra_sources_file.read_text(encoding="utf-8")) or []
        gone = [x for x in extra if x["id"] == sid]
        for x in gone:
            self.path(x["file"]).unlink(missing_ok=True)
        self.extra_sources_file.write_text(yaml.safe_dump([x for x in extra if x["id"] != sid], allow_unicode=True), encoding="utf-8")
        self.sources = [x for x in self.sources if x["id"] != sid or not gone]

    def path(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else self.root / p

    # -- research questions ----------------------------------------------------

    @property
    def base_context(self) -> dict:
        return self.cfg.get("context") or {}

    @property
    def extra_rq_file(self) -> Path:
        return self.gos_root / "grq" / "extra_research_questions.yaml"

    def add_research_question(self, rq_id: str, question: str, **fields) -> ResearchQuestion:
        """Questions asked later (grq ask --question, the review page) are kept next to the runs,
        so study.yaml stays as the researcher wrote it."""
        if not RUN_NAME.fullmatch(rq_id):
            raise StudyError("Research question id: letters, digits, - and _ only, up to 40.")
        if any(r.id == rq_id for r in self.research_questions()):
            raise StudyError(f"Research question {rq_id!r} already exists.")
        f = self.extra_rq_file
        f.parent.mkdir(parents=True, exist_ok=True)
        items = yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else []
        items = items or []
        items.append({"id": rq_id, "question": question, **{k: v for k, v in fields.items() if v}})
        f.write_text(yaml.safe_dump(items, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return self.rq(rq_id)

    def research_questions(self) -> list[ResearchQuestion]:
        out = []
        extra = yaml.safe_load(self.extra_rq_file.read_text(encoding="utf-8")) if self.extra_rq_file.exists() else []
        for r in (self.cfg.get("research_questions") or []) + (extra or []):
            if not RUN_NAME.fullmatch(str(r.get("id", ""))):
                raise StudyError(f"Research question id {r.get('id')!r}: letters, digits, - and _ only, up to 40.")
            out.append(ResearchQuestion(**{k: r.get(k, "") for k in ResearchQuestion.__dataclass_fields__}))
        return out

    def rq(self, rq_id: str) -> ResearchQuestion:
        for r in self.research_questions():
            if r.id == rq_id:
                return r
        raise StudyError(f"No research question {rq_id!r} in study.yaml. Known: "
                         + ", ".join(r.id for r in self.research_questions()))

    @property
    def has_observations(self) -> bool:
        return any(s["kind"] == "observation" for s in self.sources)

    def source_kind(self, sid: str) -> str:
        return next((s["kind"] for s in self.sources if s["id"] == sid), "interview")

    def participant(self, sid: str) -> str:
        return next((s["participant"] for s in self.sources if s["id"] == sid), sid)

    # -- qls -------------------------------------------------------------------

    @property
    def project(self):
        from qls.project import Project

        if self._project is None:
            if not (self.gos_root / "qls.toml").exists():
                raise StudyError(f"No qls project yet in {self.gos_root}. Run `grq setup {self.root}`.")
            self._project = Project(self.gos_root)
        return self._project

    def session(self, run: str, actor: str = "reviewer:grq"):
        from qls.session import Session

        return Session(self.project, run, actor)

    def runs(self) -> list[dict]:
        return self.project.ledger.runs() if (self.gos_root / "qls.toml").exists() else []
