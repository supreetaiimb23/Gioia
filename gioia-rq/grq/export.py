"""Exports of one run: Excel (paper appendix layout), the Gioia figure (SVG, PNG), REFI-QDA (.qdpx).

Level names come from study.yaml `levels` (Gioia defaults, or the paper's code/category/theme).

- xlsx: "Data structure" in the Appendix B.5 layout (Evidence | Source | concept | theme | dimension),
  plus the research question, the tree, the codebook and memos.
- svg/png: the classic three-column Gioia data structure figure.
- qdpx: REFI-QDA project (codes = dimension > theme > concept, coded text selections on the
  ingested transcripts) that MAXQDA, ATLAS.ti and NVivo import.
"""

from __future__ import annotations

import shutil
import subprocess
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape as xesc
from xml.sax.saxutils import quoteattr

from .extract import Structure, load, source_texts
from .page import plural
from .study import Study


def xlsx(study: Study, st: Structure, path: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    L = study.levels
    wb = Workbook()
    ws = wb.active
    ws.title = "Research question"
    it = st.intent
    for k, label in (("research_question", "Research question"), ("stance", "Stance"), ("prior_research", "Prior research"),
                     ("sensitizing_concepts", "Sensitizing concepts"), ("study_context", "Study context")):
        ws.append([label, it.get(k, "")])
    ws.append(["Run", st.run])
    ws.append(["Status", f"{st.status}, stage {st.stage}"])
    ws.append(["Counts", ", ".join(f"{k} {v}" for k, v in st.counts.items())])
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 120

    ds = wb.create_sheet("Data structure")
    ds.append(["Evidence", "Source", L["concept"], L["theme"], L["dimension"], "Why this quote"])
    for r in sorted(st.rows, key=lambda r: (r.dimension or "~", r.theme or "~", r.concept, r.source, r.start)):
        src = r.participant + (" (observation)" if r.kind == "observation" else "")
        ds.append([f"“{r.text}”", src, r.concept, r.theme or "(not yet in a theme)", r.dimension or "(not yet in a dimension)", r.reason])

    tree = wb.create_sheet("Tree")
    tree.append([L["dimension"], "How it answers the research question", L["theme"], f"{L['theme']} description",
                 L["concept"], f"{L['concept']} description", "Quotes"])
    nq: dict[str, int] = {}
    for r in st.rows:
        nq[r.concept_id] = nq.get(r.concept_id, 0) + 1
    for d in st.tree:
        for t in d.get("children", []):
            for c in t.get("children", []):
                tree.append([d.get("label"), " ".join(d.get("answers") or []), t.get("label"), t.get("description"),
                             c.get("label"), c.get("description"), nq.get(c["id"], 0)])

    cb = wb.create_sheet("Codebook")
    cb.append(["ID", "Label", "Status", "Definition", "Use when", "Not when"])
    for x in st.codebook:
        cb.append([x["id"], x["label"], x["status"], x.get("definition"), x.get("use_when"), x.get("not_when")])

    mm = wb.create_sheet("Memos")
    mm.append(["ID", "Kind", "Level", "By", "About", "Text"])
    for x in st.memos:
        mm.append([x["id"], x["kind"], x["level"], x["by"], ", ".join(x["about"]), x["text"]])

    head = PatternFill("solid", fgColor="E8EEF9")
    widths = {"Data structure": [70, 22, 34, 34, 34, 50], "Tree": [32, 50, 32, 50, 32, 50, 8],
              "Codebook": [8, 30, 10, 60, 40, 40], "Memos": [8, 14, 12, 18, 20, 90]}
    for sheet in wb.worksheets[1:]:
        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = head
        for i, w in enumerate(widths.get(sheet.title, [])):
            sheet.column_dimensions[chr(65 + i)].width = w
        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.freeze_panes = "A2"
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(path)
    return path


# -- figure --------------------------------------------------------------------

def _wrap(text: str, width: int) -> list[str]:
    words, lines, cur = (text or "").split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + ([cur] if cur else [])


BOX = {"b0": ("#eef4ff", "#9db5e8"), "b1": ("#f3efff", "#b9a4e6"), "b2": ("#fff2e5", "#e5b27f")}


def svg(study: Study, st: Structure, path: Path) -> Path:
    """Three columns, left to right: concepts, themes, dimensions; brackets join each group."""
    L = study.levels
    W = [400, 300, 260]
    X = [20, 470, 830]
    gap, pad, lh = 8, 8, 16
    els, y = [], 70
    title = _wrap(f"Research question: {st.intent.get('research_question', '')}", 140)
    for i, t in enumerate(title):
        els.append(f'<text x="20" y="{22 + i * 16}" font-size="14" font-weight="bold" font-family="Helvetica, Arial, sans-serif" fill="#1c1c1e">{xesc(t)}</text>')
    y = 34 + len(title) * 16 + 24
    for i, h in enumerate((plural(L["concept"]), plural(L["theme"]), plural(L["dimension"]))):
        els.append(f'<text x="{X[i]}" y="{y}" font-size="13" font-weight="bold" font-family="Helvetica, Arial, sans-serif" fill="#555555">{xesc(h)}</text>')
    y += 14

    def box(x, yy, w, text, cls, cw):
        lines = _wrap(text, cw)
        h = len(lines) * lh + 2 * pad
        els.append(f'<rect x="{x}" y="{yy}" width="{w}" height="{h}" rx="6" fill="{BOX[cls][0]}" stroke="{BOX[cls][1]}"/>')
        weight = ' font-weight="bold"' if cls == "b2" else ""
        for i, ln in enumerate(lines):
            els.append(f'<text x="{x + pad}" y="{yy + pad + 12 + i * lh}" font-size="13" '
                       f'font-family="Helvetica, Arial, sans-serif" fill="#1c1c1e"{weight}>{xesc(ln)}</text>')
        return h

    groups = [(d, d.get("children", [])) for d in st.tree]
    loose = st.unplaced.get("theme", [])
    if loose:
        groups.append(({"label": f"(no {L['dimension'].lower()} yet)"}, loose))
    for d, themes in groups:
        d_top = y
        mids = []
        for t in themes:
            t_top = y
            cys = []
            for c in t.get("children", []):
                h = box(X[0], y, W[0], c.get("label") or "", "b0", 58)
                cys.append(y + h / 2)
                y += h + gap
            if not cys:
                y += 10
            t_bot = y - gap
            th = len(_wrap(t.get("label") or "", 40)) * lh + 2 * pad
            ty = max(t_top, (t_top + t_bot) / 2 - th / 2)
            box(X[1], ty, W[1], t.get("label") or "", "b1", 40)
            for cy in cys:
                els.append(f'<path d="M{X[0] + W[0]} {cy} H{X[0] + W[0] + 24} V{ty + th / 2} H{X[1]}" fill="none" stroke="#9a9aa2" stroke-width="1"/>')
            mids.append(ty + th / 2)
            y = max(y, ty + th + gap) + 6
        d_bot = y - gap
        dh = len(_wrap(d.get("label") or "", 34)) * lh + 2 * pad
        dy = max(d_top, (d_top + d_bot) / 2 - dh / 2)
        box(X[2], dy, W[2], d.get("label") or "", "b2", 34)
        for my in mids:
            els.append(f'<path d="M{X[1] + W[1]} {my} H{X[1] + W[1] + 24} V{dy + dh / 2} H{X[2]}" fill="none" stroke="#9a9aa2" stroke-width="1"/>')
        y = max(y, dy + dh + gap) + 18
    width, height = X[2] + W[2] + 20, y + 10
    doc = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
           f'<rect width="100%" height="100%" fill="#ffffff"/>{"".join(els)}</svg>')
    path.write_text(doc, encoding="utf-8")
    return path


SVG2PNG = """ObjC.import('AppKit');
function run(argv) {
  const img = $.NSImage.alloc.initWithContentsOfFile(argv[0]);
  if (!img || img.isNil()) { throw new Error('cannot read svg'); }
  const s = img.size, k = parseFloat(argv[2]);
  const big = $.NSImage.alloc.initWithSize($.NSMakeSize(s.width * k, s.height * k));
  big.lockFocus;
  img.drawInRectFromRectOperationFraction($.NSMakeRect(0, 0, s.width * k, s.height * k), $.NSZeroRect, $.NSCompositingOperationSourceOver, 1.0);
  big.unlockFocus;
  const rep = $.NSBitmapImageRep.imageRepWithData(big.TIFFRepresentation);
  rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $()).writeToFileAtomically(argv[1], true);
}"""


def png(svg_path: Path, scale: float = 1.0) -> Path | None:
    """PNG (2x on a Retina Mac) through macOS's own SVG renderer (AppKit via osascript; no extra dependencies).
    Returns None where that is unavailable."""
    dest = svg_path.with_suffix(".png")
    if not shutil.which("osascript"):
        if shutil.which("rsvg-convert"):   # Linux servers
            r = subprocess.run(["rsvg-convert", "-z", str(2 * scale), "-b", "white", "-o", str(dest), str(svg_path)], capture_output=True)
            return dest if r.returncode == 0 and dest.exists() else None
        return None
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", SVG2PNG, str(svg_path.resolve()), str(dest.resolve()), str(scale)],
                       capture_output=True, text=True)
    return dest if r.returncode == 0 and dest.exists() else None


# -- REFI-QDA ------------------------------------------------------------------

def _guid() -> str:
    return str(uuid.uuid4())


COLORS = {"dimension": "#E5B27F", "theme": "#B9A4E6", "concept": "#9DB5E8"}


def qdpx(study: Study, st: Structure, path: Path) -> Path:
    """REFI-QDA project 1.0: Sources/<guid>.txt are the ingested transcripts (the text quotes are
    offsets into), so coded selections land on exactly the words qls verified."""
    L = study.levels
    texts = source_texts(study, st.run)
    user = _guid()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    code_guid: dict[str, str] = {}

    def code_xml(node: dict, level: str) -> str:
        g = code_guid.setdefault(node["id"], _guid())
        kids = ""
        if level == "dimension":
            kids = "".join(code_xml(t, "theme") for t in node.get("children", []))
        elif level == "theme":
            kids = "".join(code_xml(c, "concept") for c in node.get("children", []))
        desc = node.get("description") or ""
        if level == "dimension" and node.get("answers"):
            desc = (desc + "\nAnswers the research question: " + " ".join(node["answers"])).strip()
        d = f"<Description>{xesc(desc)}</Description>" if desc else ""
        name = f"{node.get('label') or node['id']}"
        return (f'<Code guid="{g}" name={quoteattr(name)} isCodable="true" color="{COLORS[level]}">{d}{kids}</Code>')

    codes = "".join(code_xml(d, "dimension") for d in st.tree)
    for t in st.unplaced.get("theme", []):
        codes += code_xml(t, "theme")
    for c in st.unplaced.get("concept", []):
        codes += code_xml(c, "concept")
    root_guid = _guid()
    codes = (f'<Code guid="{root_guid}" name={quoteattr("RQ: " + st.intent.get("research_question", "")[:200])} '
             f'isCodable="false" color="#888888"><Description>{xesc(L["dimension"] + " > " + L["theme"] + " > " + L["concept"] + "; run " + st.run)}'
             f'</Description>{codes}</Code>')

    sel_by_src: dict[str, list[str]] = {}
    for r in st.rows:
        if r.concept_id not in code_guid:
            continue
        sel_by_src.setdefault(r.source, []).append(
            f'<PlainTextSelection guid="{_guid()}" name={quoteattr(r.text[:60])} startPosition="{r.start}" endPosition="{r.end}" '
            f'creatingUser="{user}" creationDateTime="{now}">'
            f'<Description>{xesc(r.reason)}</Description>'
            f'<Coding guid="{_guid()}" creatingUser="{user}" creationDateTime="{now}"><CodeRef targetGUID="{code_guid[r.concept_id]}"/></Coding>'
            f"</PlainTextSelection>")

    sources, files = [], {}
    for sid, text in texts.items():
        g = _guid()
        files[f"Sources/{g}.txt"] = text
        sources.append(f'<TextSource guid="{g}" name={quoteattr(study.participant(sid))} plainTextPath="internal://{g}.txt" '
                       f'creatingUser="{user}" creationDateTime="{now}">{"".join(sel_by_src.get(sid, []))}</TextSource>')

    notes = "".join(f'<Note guid="{_guid()}" name={quoteattr(m["id"] + " " + m["kind"])} creatingUser="{user}" creationDateTime="{now}">'
                    f'<PlainTextContent>{xesc(m["text"])}</PlainTextContent></Note>' for m in st.memos)
    qde = ('<?xml version="1.0" encoding="utf-8"?>'
           f'<Project xmlns="urn:QDA-XML:project:1.0" name={quoteattr(f"{study.name} {st.run}")} origin="grq (Gioia-on-steroids)" '
           f'creatingUserGUID="{user}" creationDateTime="{now}">'
           f'<Users><User guid="{user}" name="grq"/></Users>'
           f"<CodeBook><Codes>{codes}</Codes></CodeBook>"
           f"<Sources>{''.join(sources)}</Sources>"
           + (f"<Notes>{notes}</Notes>" if notes else "") +
           f"<Description>{xesc('Research question: ' + st.intent.get('research_question', ''))}</Description>"
           "</Project>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.qde", qde)
        for name, text in files.items():
            z.writestr(name, text)
    return path


def export_all(study: Study, run: str, formats: list[str] | None = None) -> list[Path]:
    formats = formats or ["xlsx", "svg", "png", "qdpx", "html", "site"]
    st = load(study, run)
    d = study.out / run
    d.mkdir(parents=True, exist_ok=True)
    out = []
    if "xlsx" in formats:
        out.append(xlsx(study, st, d / f"{run}_data_structure.xlsx"))
    if "svg" in formats or "png" in formats:
        s = svg(study, st, d / f"{run}_gioia.svg")
        out.append(s)
        if "png" in formats:
            p = png(s)
            if p:
                out.append(p)
    if "qdpx" in formats:
        out.append(qdpx(study, st, d / f"{run}.qdpx"))
    if "html" in formats:
        from qls.report import build, to_html

        f = d / f"{run}_report.html"
        f.write_text(to_html(build(study.session(run))), encoding="utf-8")
        out.append(f)
    if "site" in formats:
        from qls.site import write

        out.append(write(study.project, run, d / f"{run}_site.html"))
    return out
