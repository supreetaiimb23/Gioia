"""Side-by-side comparison of runs on the same corpus (one run per research question).

Shows what the research question changed:
- selection: which passages each question made relevant (coverage of the corpus, pairwise Jaccard);
- structure: each run's aggregate dimensions and themes next to each other;
- the same passage coded differently under each question;
- passages only one question picked up.
Pairwise structure agreement on shared passages (adjusted Rand, NMI per level) comes from qls.analysis.
"""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

from .extract import Structure, corpus_segments, load
from .page import e, page, plural, table
from .study import Study


def _pairwise(study: Study, runs: list[str]) -> list[dict]:
    from qls.analysis import compare_groups, segment_groups

    out = []
    groups = {}
    for r in runs:
        s = study.session(r)
        groups[r] = (segment_groups(s.G, s.db, s.m), s.m.levels())
    for a, b in combinations(runs, 2):
        ga, levels = groups[a]
        gb, _ = groups[b]
        res = compare_groups(ga, gb, levels)
        out.append({"a": a, "b": b, **res})
    return out


def build(study: Study, runs: list[str]) -> dict:
    structs = {r: load(study, r) for r in runs}
    segs = corpus_segments(study, runs[0])
    by_seg: dict[str, dict[str, list]] = {}
    for r, st in structs.items():
        for row in st.rows:
            by_seg.setdefault(row.segment, {}).setdefault(r, []).append(row)
    shared = {k: v for k, v in by_seg.items() if len(v) >= 2}
    only = {r: sorted(k for k, v in by_seg.items() if list(v) == [r]) for r in runs}
    return {"runs": runs, "structs": structs, "segments": segs, "by_seg": by_seg, "shared": shared, "only": only,
            "pairwise": _pairwise(study, runs) if len(runs) > 1 else []}


def _label(study: Study, row) -> str:
    parts = []
    if row.dimension:
        parts.append(f"<span class=d>{e(row.dimension)}</span>")
    if row.theme:
        parts.append(f"<span class=t>{e(row.theme)}</span>")
    parts.append(f"<span class=c>{e(row.concept)}</span>")
    return " › ".join(parts)


def to_html(study: Study, c: dict) -> str:
    L = study.levels
    runs, structs, segs = c["runs"], c["structs"], c["segments"]
    n_segs = len(segs)
    b = [f"<h1>Same data, different research questions</h1><p class=mut>Study <b>{e(study.name)}</b> · "
         f"{len({v['source'] for v in segs.values()})} sources · {n_segs} quotable passages · runs: {e(', '.join(runs))}</p>"]

    b.append("<h2>Research questions</h2><div class=grid>")
    for r in runs:
        st = structs[r]
        cnt = st.counts
        cov = len(st.segments)
        b.append(f"<div class=card><div class=tag>{e(r)}</div> <span class='tag'>{e(st.status)} · stage {e(str(st.stage))}</span>"
                 f"<p><b>{e(st.intent.get('research_question', ''))}</b></p>"
                 f"<p class='small mut'>{cnt.get('dimension', 0)} {e(plural(L['dimension']).lower())} · {cnt.get('theme', 0)} "
                 f"{e(plural(L['theme']).lower())} · {cnt.get('concept', 0)} {e(plural(L['concept']).lower())} · "
                 f"{len(st.rows)} quotes · {cov}/{n_segs} passages coded ({(100 * cov / n_segs) if n_segs else 0:.0f}%)</p></div>")
    b.append("</div>")

    if c["pairwise"]:
        b.append("<h2>How much the question changed the coding</h2><p class='small mut'>Selection: share of coded passages "
                 "both runs coded (Jaccard; 1 = same passages). Structure: on passages both coded, do they group them the same "
                 "way (adjusted Rand: 1 = identical, 0 = chance). Lower numbers mean the research question changed more.</p>")
        rows = []
        for p in c["pairwise"]:
            lv = p["levels"]
            sel = p["selection"]
            rows.append([e(p["a"]), e(p["b"]), f"{sel['both']}", f"{sel['jaccard'] if sel['jaccard'] is not None else '—'}"]
                        + [f"{lv[k]['ari'] if lv.get(k, {}).get('ari') is not None else '—'}" for k in ("concept", "theme", "dimension")])
        b.append(table(["Run A", "Run B", "Passages in both", "Selection (Jaccard)", f"ARI {L['concept']}",
                        f"ARI {L['theme']}", f"ARI {L['dimension']}"], rows, {2, 3, 4, 5, 6}))

    b.append(f"<h2>Data structures side by side</h2><div class=grid>")
    for r in runs:
        st = structs[r]
        inner = []
        for d in st.tree:
            th = "".join(f"<li><span class=t>{e(t.get('label') or '')}</span> <span class='small mut'>"
                         f"({len(t.get('children', []))} {e(plural(L['concept']).lower())})</span></li>" for t in d.get("children", []))
            ans = "".join(f"<p class='small mut'>Answers the question: {e(a)}</p>" for a in d.get("answers") or [])
            inner.append(f"<div class=card><span class=d>{e(d.get('label') or '')}</span>{ans}<ul>{th}</ul></div>")
        loose = st.unplaced.get("theme", [])
        if loose:
            inner.append("<div class=card><span class=mut>Themes not yet in a dimension</span><ul>" + "".join(
                f"<li><span class=t>{e(t.get('label') or '')}</span></li>" for t in loose) + "</ul></div>")
        if not inner:
            inner.append(f"<p class=mut>No {e(plural(L['dimension']).lower())} yet (stage {e(str(st.stage))}).</p>")
        b.append(f"<div><h3>{e(r)}</h3>{''.join(inner)}</div>")
    b.append("</div>")

    shared = c["shared"]
    b.append(f"<h2>Same passage, different coding ({len(shared)})</h2><p class='small mut'>Passages coded under more than "
             f"one research question, with how each run coded them ({e(L['dimension'])} › {e(L['theme'])} › {e(L['concept'])}).</p>")
    rows = []
    for k in sorted(shared, key=lambda x: (segs.get(x, {}).get("source", ""), x)):
        cells = [f"<span class='small mut'>{e(k)}</span><blockquote class=q>{e(segs.get(k, {}).get('text', '')[:600])}</blockquote>"]
        for r in runs:
            rs = shared[k].get(r, [])
            cells.append("<br>".join(_label(study, x) for x in rs) or "<span class=mut>not coded</span>")
        rows.append(cells)
    b.append(table(["Passage"] + runs, rows))

    b.append("<h2>Passages only one question picked up</h2>")
    for r in runs:
        ks = c["only"][r]
        items = "".join(f"<li><span class='small mut'>{e(k)}</span> {_label(study, c['by_seg'][k][r][0])}"
                        f"<blockquote class=q>{e(segs.get(k, {}).get('text', '')[:400])}</blockquote></li>" for k in ks)
        b.append(f"<details><summary><b>{e(r)}</b>: {len(ks)} passages</summary><ul>{items}</ul></details>")

    uncoded = [k for k in segs if k not in c["by_seg"]]
    b.append(f"<h2>Passages no question coded ({len(uncoded)})</h2><details><summary class=mut>show</summary><ul>"
             + "".join(f"<li><span class='small mut'>{e(k)}</span> {e(segs[k]['text'][:300])}</li>" for k in uncoded) + "</ul></details>")
    return page(f"{study.name}: research questions compared", "".join(b))


def to_xlsx(study: Study, c: dict, path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    L = study.levels
    wb = Workbook()
    ws = wb.active
    ws.title = "Research questions"
    ws.append(["Run", "Research question", "Status", "Stage", L["dimension"] + "s", L["theme"] + "s", L["concept"] + "s",
               "Quotes", "Passages coded", "Passages in corpus"])
    for r in c["runs"]:
        st = c["structs"][r]
        ws.append([r, st.intent.get("research_question", ""), st.status, st.stage, st.counts.get("dimension", 0),
                   st.counts.get("theme", 0), st.counts.get("concept", 0), len(st.rows), len(st.segments), len(c["segments"])])
    if c["pairwise"]:
        ws2 = wb.create_sheet("Agreement")
        ws2.append(["Run A", "Run B", "Passages in both", "Selection Jaccard"] +
                   [f"{x} {L[k]}" for k in ("concept", "theme", "dimension") for x in ("ARI", "NMI")])
        for p in c["pairwise"]:
            lv = p["levels"]
            ws2.append([p["a"], p["b"], p["selection"]["both"], p["selection"]["jaccard"]] +
                       [lv.get(k, {}).get(x) for k in ("concept", "theme", "dimension") for x in ("ari", "nmi")])
    ws3 = wb.create_sheet("Passages by question")
    ws3.append(["Passage", "Source", "Text"] + [f"{r}: {L['dimension']} › {L['theme']} › {L['concept']}" for r in c["runs"]])
    for k, v in sorted(c["segments"].items(), key=lambda x: (x[1]["source"], x[0])):
        cells = []
        for r in c["runs"]:
            rs = c["by_seg"].get(k, {}).get(r, [])
            cells.append("\n".join(" › ".join(x for x in (row.dimension, row.theme, row.concept) if x) for row in rs))
        ws3.append([k, v["source"], v["text"]] + cells)
    for sheet in wb.worksheets:
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = 60 if col[0].column_letter in "BC" else 22
            for cell in col:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(path)


def write(study: Study, runs: list[str]) -> tuple[Path, Path]:
    c = build(study, runs)
    stem = "compare_" + "_vs_".join(runs)
    h, x = study.out / f"{stem}.html", study.out / f"{stem}.xlsx"
    h.write_text(to_html(study, c), encoding="utf-8")
    to_xlsx(study, c, x)
    return h, x
