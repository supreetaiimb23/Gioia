"""Prepare raw files for qls: read any document, clean it, find the speakers, anonymise.

Only prepared/ text is ingested, so nothing in raw/ reaches a model. Every run of `grq prep`
rewrites prepared/ and prepared/prep_report.json (what changed, and warnings to check).

Reading: .docx (incl. tables), .pdf (text layer), .doc/.rtf/.odt/.html via macOS textutil,
.txt/.md in UTF-8, UTF-16 or Windows-1252.

Speakers, without configuration:
- label formats: "Me: ...", "**Me:** ...", "[00:01:02] Me: ...", "Me (00:01): ...",
  "Speaker 1  0:02" on its own line (Otter/Zoom), "Me:" alone on a line (Word tables);
- invisible marks (RLM/LRM, BOM, zero-width) removed, they break label detection;
- one-off misspellings of a recurring label are merged ("Dictor" -> "Doctor");
- the interviewer is taken from study.yaml, else a usual name (Me, Interviewer, Q, I, ...),
  else the speaker who asks the most questions; it becomes "Interviewer" (never quoted).
Observation notes (kind: observation) become "Observation: <paragraph>" turns.
Redactions are whole-word, case-insensitive, longest first; emails and phones always masked.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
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
PANDOC = {".rtf": "rtf", ".odt": "odt", ".html": "html", ".htm": "html"}   # used where macOS textutil is missing
TEXTUTIL = {".doc", ".rtf", ".rtfd", ".odt", ".html", ".htm", ".wordml", ".webarchive"}
SUPPORTED = {".docx", ".pdf", ".txt", ".md", ".markdown"} | TEXTUTIL
INTERVIEWER_NAMES = {"me", "interviewer", "int", "i", "q", "question", "researcher", "moderator", "facilitator",
                     "interviewer 1", "iv", "ir"}

_TS = r"\[?\(?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\)?\]?"
_NAME = r"[A-Za-z][\w.'\-]*(?: [\w.'\-]+){0,3}"
SPEAKER_LINE = re.compile(rf"^\s*(?:{_TS}\s*[-–]?\s*)?(?:\*\*|__)?(?P<label>{_NAME})(?:\*\*|__)?\s*(?:{_TS})?\s*(?:\*\*|__)?\s*[:：]\s*(?:\*\*|__)?\s*(?P<text>.*)$")
LABEL_TS_LINE = re.compile(rf"^\s*(?P<label>{_NAME})\s+{_TS}\s*$")


def read_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    lines = []
    body = root.find(f"{W}body")
    for block in (body if body is not None else root):
        if block.tag == f"{W}tbl":   # table rows: cells joined, so "Me | text" becomes "Me: text"
            for row in block.iter(f"{W}tr"):
                cells = [" ".join(_para(p) for p in c.iter(f"{W}p")).strip() for c in row.iter(f"{W}tc")]
                cells = [c for c in cells if c]
                if len(cells) >= 2 and len(cells[0]) <= 30 and not cells[0].endswith(":"):
                    lines.append(f"{cells[0]}: {' '.join(cells[1:])}")
                else:
                    lines.append(" ".join(cells))
        elif block.tag == f"{W}p":
            lines.append(_para(block))
    return "\n".join(lines)


def _para(p) -> str:
    parts = []
    for node in p.iter():
        if node.tag == f"{W}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{W}tab":
            parts.append("\t")
        elif node.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts)


def read_bytes_text(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def read_raw(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".docx":
        return read_docx(path)
    if suf in (".txt", ".md", ".markdown"):
        return read_bytes_text(path.read_bytes())
    if suf == ".pdf":
        import logging

        from pypdf import PdfReader

        logging.getLogger("pypdf").setLevel(logging.ERROR)

        text = "\n".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages)
        if len(text.strip()) < 200:
            raise StudyError(f"{path.name}: the PDF has almost no text layer (scanned?). OCR it or export to .docx first.")
        return text
    if suf in TEXTUTIL and shutil.which("textutil"):
        r = subprocess.run(["textutil", "-convert", "txt", "-stdout", str(path)], capture_output=True)
        if r.returncode == 0:
            return read_bytes_text(r.stdout)
        raise StudyError(f"{path.name}: could not convert ({r.stderr.decode(errors='replace')[:200]}).")
    if suf in TEXTUTIL and suf in PANDOC and shutil.which("pandoc"):
        r = subprocess.run(["pandoc", "-f", PANDOC[suf], "-t", "plain", "--wrap=none", str(path)], capture_output=True)
        if r.returncode == 0:
            return read_bytes_text(r.stdout)
        raise StudyError(f"{path.name}: could not convert ({r.stderr.decode(errors='replace')[:200]}).")
    if suf in TEXTUTIL:
        raise StudyError(f"{path.name}: this server cannot read {suf} files. Save it as .docx and upload that.")
    if suf == ".pages":
        raise StudyError(f"{path.name}: export Pages files to .docx (File > Export To > Word) and upload that.")
    raise StudyError(f"{path.name}: unsupported format. Use .docx, .pdf, .doc, .rtf, .odt, .txt or .md.")


def strip_invisible(text: str) -> tuple[str, int]:
    n = 0
    out = []
    for ch in text:
        if unicodedata.category(ch) == "Cf":
            n += 1
            continue
        out.append("\n" if ch in "  " else ch)
    return "".join(out).replace("\r\n", "\n").replace("\r", "\n").replace(" ", " "), n


def _label_lines(text: str) -> list[list]:
    """[label or None, text] per line, with label formats unified."""
    out = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = LABEL_TS_LINE.match(ln)
        if m:                                       # "Speaker 1  0:02" then the words on the next line
            out.append([m.group("label").strip(), ""])
            i += 1
            continue
        m = SPEAKER_LINE.match(ln)
        if m and not re.match(r"^\s*https?$", m.group("label"), re.I):
            out.append([m.group("label").strip(), m.group("text").strip()])
        else:
            out.append([None, ln])
        i += 1
    return out


def normalise_speakers(text: str, aliases: dict[str, str], interviewer: list[str]) -> tuple[str, Counter, list[str]]:
    """Unify label formats, merge misspelt labels, name the interviewer "Interviewer".
    Returns (text, changes, warnings)."""
    from rapidfuzz import fuzz

    rows = _label_lines(text)
    for r in rows:   # prose that happens to contain a colon is not a speaker
        if r[0] and (len(r[0].split()) > 3 or r[0].split()[0].lower() in PROSE):
            r[1], r[0] = _orig(r[0], r[1]), None
    casing = {}
    for lab, n in Counter(lab for lab, _ in rows if lab).most_common():
        casing.setdefault(lab.lower(), lab[0].upper() + lab[1:])
    for r in rows:
        if r[0]:
            r[0] = casing[r[0].lower()]
    counts = Counter(lab for lab, _ in rows if lab)
    changed: Counter = Counter()
    warnings: list[str] = []
    alias = {a.lower(): b for a, b in aliases.items()}
    recurring = [lab for lab, n in counts.items() if n >= 3]
    for lab, n in counts.items():
        if lab.lower() in alias or n >= 3:
            continue
        best = max(recurring, key=lambda r: fuzz.ratio(lab.lower(), r.lower()), default=None)
        if best and len(lab) >= 2 and fuzz.ratio(lab.lower(), best.lower()) >= 70 and lab.lower() != best.lower():
            alias[lab.lower()] = best
            warnings.append(f"label '{lab}' ({n}x) looks like a typo of '{best}': merged")
    canon = lambda lab: alias.get(lab.lower(), lab)
    speakers = Counter(canon(lab) for lab, _ in rows if lab)
    speakers = Counter({k: v for k, v in speakers.items() if v >= 2})
    # a label used once that is not a typo is prose ("Note: ..."): keep it as text
    iv_names = {x.lower() for x in interviewer}
    iv = [s for s in speakers if s.lower() in iv_names] or [s for s in speakers if s.lower() in INTERVIEWER_NAMES]
    if not iv and len(speakers) >= 2:
        turns, cur = [], None   # a turn runs until the next label (Otter puts the text on the next line)
        for lab, t in rows:
            if lab:
                cur = [canon(lab), t]
                turns.append(cur)
            elif cur is not None and t.strip():
                cur[1] = (cur[1] + " " + t).strip()

        def qratio(spk):
            ts = [t for lab, t in turns if lab == spk]
            return sum(t.rstrip().endswith("?") for t in ts) / max(len(ts), 1)
        guess = max(speakers, key=qratio)
        if qratio(guess) > 0.2:
            iv = [guess]
            warnings.append(f"interviewer guessed as '{guess}' (asks the most questions); set speakers.interviewer to be sure")
    if not speakers:
        warnings.append("no speaker labels found: the whole text is treated as the informant's words")
    elif len(speakers) == 1:
        warnings.append(f"only one speaker ('{next(iter(speakers))}'): no interviewer found")
    elif not iv:
        warnings.append("no interviewer found among " + ", ".join(speakers) + "; set speakers.interviewer in study.yaml")
    rename = {s: "Interviewer" for s in iv}
    out = []
    for lab, t in rows:
        if lab and canon(lab) in speakers:
            new = rename.get(canon(lab), canon(lab))
            if new != lab:
                changed[f"{lab} -> {new}"] += 1
            out.append(f"{new}: {t}".rstrip() if t else f"{new}:")
        else:
            out.append(t if lab is None else _orig(lab, t))
    return "\n".join(out), changed, warnings


PROSE = {"for", "so", "note", "the", "but", "and", "example", "because", "e.g", "i.e", "ie", "eg", "also", "then",
         "now", "here", "there", "this", "that", "what", "why", "how", "when", "where", "which", "if", "in", "on", "at",
         "to", "my", "our", "your", "his", "her", "their", "its", "we", "they", "he", "she", "it", "you", "time", "date",
         "re", "subject", "http", "https", "www"}


def _orig(lab: str, t: str) -> str:
    return f"{lab}: {t}"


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


def prepare_one(study: Study, s: dict) -> dict:
    sp = study.cfg.get("speakers") or {}
    terms = study.redact_terms
    raw = study.path(s["file"])
    if not raw.exists():
        raise StudyError(f"Source {s['id']}: file not found: {raw}")
    text, invisible = strip_invisible(read_raw(raw))
    speakers: Counter = Counter()
    warnings: list[str] = []
    if s["kind"] == "observation":
        text = as_observations(text)
    else:
        text, speakers, warnings = normalise_speakers(text, sp.get("aliases") or {}, sp.get("interviewer") or [])
    text, hits = redact(text, terms)
    if len(text.strip()) < 200:
        warnings.append(f"very little text ({len(text.strip())} characters)")
    dest = study.prepared / f"{s['id']}.txt"
    dest.write_text(text.strip() + "\n", encoding="utf-8")
    labels = Counter(m.group(2).strip() for m in LABEL.finditer(text))
    return {"id": s["id"], "kind": s["kind"], "raw": str(raw), "prepared": str(dest), "chars": len(text),
            "invisible_chars_removed": invisible, "speaker_changes": dict(speakers),
            "speaker_labels": {k: v for k, v in labels.items() if v >= 2}, "redactions": dict(hits), "warnings": warnings}


def prepare(study: Study) -> dict:
    study.prepared.mkdir(parents=True, exist_ok=True)
    report = {"sources": [prepare_one(study, s) for s in study.sources]}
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
    known = {k.lower() for k in study.redact_terms}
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
