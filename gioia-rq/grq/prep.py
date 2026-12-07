"""Prepare raw files for qls: read, clean, normalise speakers, anonymise, mark observation notes.

Only prepared/ text is ingested, so nothing in raw/ reaches a model. Every run of `grq prep`
rewrites prepared/ and prepared/prep_report.json (what was replaced, where, how often).

- .docx is read directly (no Docling); .txt/.md as is.
- Invisible format characters (RLM/LRM marks, BOM, bidi isolates) are removed: they sit in front
  of speaker labels in WhatsApp/Word exports and stop label detection.
- Speaker aliases fix typos ("Dictor" -> "Doctor"); interviewer labels ("Me") become
  "Interviewer", which qls recognises.
- Redactions are whole-word, case-insensitive, longest first. Emails and phone numbers are
  always masked.
- Observation notes (kind: observation) become "Observation: <paragraph>" turns, so they are
  quotable evidence but visibly the researcher's notes, not an informant's words.
"""

from __future__ import annotations

import json
import re
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from .study import Study, StudyError

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d \-]{8,}\d)(?!\w)")
LABEL = re.compile(r"^(\s*)([A-Za-z][\w .'\-]{0,30}?)(\s*:\s*)", re.M)


def read_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    paras = []
    for p in root.iter(f"{W}p"):
        parts = []
        for node in p.iter():
            if node.tag == f"{W}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{W}tab":
                parts.append("\t")
            elif node.tag in (f"{W}br", f"{W}cr"):
                parts.append("\n")
        paras.append("".join(parts))
    return "\n".join(paras)


def read_raw(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        return read_docx(path)
    if path.suffix.lower() in (".txt", ".md", ".markdown"):
        return path.read_text(encoding="utf-8", errors="replace")
    raise StudyError(f"{path.name}: give .docx, .txt or .md (convert other formats first).")


def strip_invisible(text: str) -> tuple[str, int]:
    n = 0
    out = []
    for ch in text:
        if unicodedata.category(ch) == "Cf":
            n += 1
            continue
        out.append("\n" if ch in "  " else ch)
    return "".join(out).replace("\r\n", "\n").replace("\r", "\n").replace(" ", " "), n


def normalise_speakers(text: str, aliases: dict[str, str], interviewer: list[str]) -> tuple[str, Counter]:
    want = {a.lower(): b for a, b in aliases.items()}
    want.update({x.lower(): "Interviewer" for x in interviewer})
    changed: Counter = Counter()

    def sub(m: re.Match) -> str:
        label = m.group(2).strip()
        new = want.get(label.lower())
        if not new:
            return m.group(0)
        changed[f"{label} -> {new}"] += 1
        return f"{m.group(1)}{new}: "

    text = LABEL.sub(sub, text)
    # "Doctor:So" -> "Doctor: So" for every recurring label: qls needs a space after the colon.
    recurring = {lab for lab, n in Counter(m.group(2).strip() for m in LABEL.finditer(text)).items() if n >= 2}
    if recurring:
        alt = "|".join(re.escape(x) for x in sorted(recurring, key=len, reverse=True))
        text = re.sub(rf"^(\s*)({alt})\s*:\s*", lambda m: f"{m.group(1)}{m.group(2)}: ", text, flags=re.M)
    return text, changed


def redact(text: str, terms: dict[str, str]) -> tuple[str, Counter]:
    hits: Counter = Counter()
    for term in sorted(terms, key=len, reverse=True):
        pat = re.compile(rf"(?<![\w]){re.escape(term)}(?![\w])", re.I)
        text, n = pat.subn(terms[term], text)
        if n:
            hits[term] += n
    text, n = EMAIL.subn("[email]", text)
    if n:
        hits["<email>"] += n
    text, n = PHONE.subn("[phone]", text)
    if n:
        hits["<phone>"] += n
    return text, hits


def as_observations(text: str) -> str:
    paras = [" ".join(p.split()) for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    return "\n\n".join(f"Observation: {p}" for p in paras)


def prepare(study: Study) -> dict:
    sp = study.cfg.get("speakers") or {}
    aliases = sp.get("aliases") or {}
    interviewer = sp.get("interviewer") or []
    terms = {str(k): str(v) for k, v in (study.cfg.get("redact") or {}).items()}
    study.prepared.mkdir(parents=True, exist_ok=True)
    report = {"sources": []}
    for s in study.sources:
        raw = study.path(s["file"])
        if not raw.exists():
            raise StudyError(f"Source {s['id']}: file not found: {raw}")
        text, invisible = strip_invisible(read_raw(raw))
        speakers: Counter = Counter()
        if s["kind"] == "observation":
            text = as_observations(text)
        else:
            text, speakers = normalise_speakers(text, aliases, interviewer)
        text, hits = redact(text, terms)
        dest = study.prepared / f"{s['id']}.txt"
        dest.write_text(text.strip() + "\n", encoding="utf-8")
        labels = Counter(m.group(2).strip() for m in LABEL.finditer(text))
        report["sources"].append({
            "id": s["id"], "kind": s["kind"], "raw": str(raw), "prepared": str(dest), "chars": len(text),
            "invisible_chars_removed": invisible, "speaker_changes": dict(speakers),
            "speaker_labels": {k: v for k, v in labels.items() if v >= 2}, "redactions": dict(hits),
        })
    (study.prepared / "prep_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return report


# Words that start with a capital but are not names; used only to rank redaction suggestions.
COMMON = set("""I I'm I've I'll Me Sir Doctor Interviewer Observation Okay OK Yes No So And But See The This That
There These Those When What Why How Where Who Which If In On At For From With By To As It Its We You They He She
Right Yeah Like Now Then Also Even Because Many Some Sometimes All Any Every Dr MD MS MBBS DM DNB EMR HIT IT OPD
OT ICU CT MRI ENT IPD Emergency English Hindi Gujarati India Indian Ok Mr Mrs Ms Madam""".split())


def suggest_redactions(study: Study, top: int = 60) -> list[tuple[str, int, str]]:
    """Capitalised words and 'X hospital' phrases that may name people, hospitals or places.
    Only a list for the researcher to check; nothing is redacted automatically."""
    seen: Counter = Counter()
    example: dict[str, str] = {}
    known = {k.lower() for k in (study.cfg.get("redact") or {})}
    pat = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}(?:\s+(?:hospital|institute|clinic|college))?")
    for s in study.sources:
        text, _ = strip_invisible(read_raw(study.path(s["file"])))
        for m in pat.finditer(text):
            w = m.group(0).strip()
            words = w.split()
            while words and words[0] in COMMON:
                words = words[1:]
            w = " ".join(words)
            if not w or w.lower() in known or any(x.lower() in known for x in words):
                continue
            seen[w] += 1
            example.setdefault(w, " ".join(text[max(0, m.start() - 50):m.end() + 50].split()))
    return [(w, n, example[w]) for w, n in seen.most_common(top)]
