"""Score a run against a published coding (e.g. the paper's Appendix B.5), and probe the model's priors.

Evaluation only: the reference never goes to the coding agent, and nothing here changes how the
agent codes. Use it to judge a run, not to tune prompts towards the paper.

Levels: reference code/category/theme are compared with GOS concept/theme/dimension.

1. Evidence: each reference quote is located in the corpus (fuzzy match to a passage). For located
   quotes: did the run code that passage, and what did it call it?
2. Labels, lexical: best match by token overlap for every reference label at each level.
3. Labels, judged (--judge): a model rates, for each reference category and theme, how closely
   the run's structure captures it (0 none .. 3 same idea).
4. Probes (--probe): recall (does the model know the paper?) and brief-only (what structure does
   it predict from the research question alone, with no data?). If the run looks like the
   brief-only prediction, the data did little of the work; if the model knows the paper, a close
   match to it says little.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import yaml
from rapidfuzz import fuzz

from .extract import Structure, corpus_segments, load
from .llm import ask, parse_json
from .page import e, page, plural, table
from .study import Study, StudyError

PAIRS = [("code", "concept"), ("category", "theme"), ("theme", "dimension")]
LOCATE_MIN = 80


def load_reference(study: Study, path: str | None = None) -> dict:
    rel = path or study.cfg.get("reference")
    if not rel:
        raise StudyError("No reference in study.yaml (reference: path/to/reference.yaml).")
    ref = yaml.safe_load(study.path(rel).read_text(encoding="utf-8"))
    for r in ref["rows"]:
        for k in ("evidence", "code", "category", "theme"):
            r[k] = " ".join(str(r.get(k, "")).split())
    return ref


def _norm(t: str) -> str:
    return " ".join(t.lower().replace("…", " ").replace("..", " ").split())


def locate(ref: dict, segs: dict[str, dict]) -> dict[str, dict]:
    """evidence -> {segment, score} for each distinct reference quote (best passage by partial match)."""
    out = {}
    for ev in dict.fromkeys(r["evidence"] for r in ref["rows"]):
        best, score = None, 0.0
        q = _norm(ev)[:400]
        for sid, s in segs.items():
            sc = fuzz.partial_ratio(q, _norm(s["text"])) if len(q) <= len(s["text"]) + 40 else fuzz.partial_ratio(_norm(s["text"]), q)
            if sc > score:
                best, score = sid, sc
        out[ev] = {"segment": best if score >= LOCATE_MIN else None, "score": round(score, 1), "candidate": best}
    return out


def _labels(st: Structure, level: str) -> list[dict]:
    seen, out = set(), []
    for r in st.rows:
        i, lab, desc = {"concept": (r.concept_id, r.concept, r.concept_desc), "theme": (r.theme_id, r.theme, r.theme_desc),
                        "dimension": (r.dimension_id, r.dimension, r.dimension_desc)}[level]
        if i and i not in seen:
            seen.add(i)
            out.append({"id": i, "label": lab, "description": desc})
    if level == "theme":
        for t in st.unplaced.get("theme", []):
            if t["id"] not in seen:
                out.append({"id": t["id"], "label": t.get("label") or "", "description": t.get("description") or ""})
    return out


def lexical(ref: dict, st: Structure) -> dict[str, list[dict]]:
    out = {}
    for rl, gl in PAIRS:
        cands = _labels(st, gl)
        rows = []
        for lab in dict.fromkeys(r[rl] for r in ref["rows"]):
            best = max(cands, key=lambda c: fuzz.token_set_ratio(_norm(lab), _norm(c["label"] + " " + c["description"])), default=None)
            sc = fuzz.token_set_ratio(_norm(lab), _norm(best["label"] + " " + best["description"])) if best else 0
            rows.append({"reference": lab, "match": best, "score": round(sc, 1)})
        out[rl] = rows
    return out


JUDGE = """You compare two qualitative coding structures of overlapping interview data.

REFERENCE (published, {n_ref} rows: code > category > theme):
{reference}

CANDIDATE (an analysis run: concept > 2nd-order theme > aggregate dimension):
{candidate}

For every distinct reference CATEGORY and every distinct reference THEME, find the candidate element
(any level) that best captures the same idea, and rate it:
3 = same idea, 2 = close (overlapping, different emphasis), 1 = related but different, 0 = nothing comparable.
Judge meaning, not wording. Do not reward generic labels that would fit anything.

Reply with JSON only:
{{"categories": [{{"reference": "...", "best": "candidate id or null", "best_label": "...", "score": 0, "why": "one sentence"}}],
  "themes": [{{"reference": "...", "best": "...", "best_label": "...", "score": 0, "why": "..."}}],
  "candidate_only": ["candidate labels with no counterpart in the reference"],
  "summary": "two or three sentences"}}"""


def judge(ref: dict, st: Structure, model: str) -> dict:
    refs = "\n".join(f"- code: {r['code']} | category: {r['category']} | theme: {r['theme']}" for r in ref["rows"])
    cand = []
    for d in st.tree:
        cand.append(f"[{d['id']}] DIMENSION {d.get('label')}: {d.get('description') or ''}")
        for t in d.get("children", []):
            cand.append(f"  [{t['id']}] THEME {t.get('label')}: {t.get('description') or ''}")
            for c in t.get("children", []):
                cand.append(f"    [{c['id']}] concept {c.get('label')}")
    for t in st.unplaced.get("theme", []):
        cand.append(f"[{t['id']}] THEME (no dimension) {t.get('label')}: {t.get('description') or ''}")
    if not cand:
        raise StudyError(f"Run {st.run} has no themes or dimensions yet; judge needs a structure.")
    r = ask(JUDGE.format(n_ref=len(ref["rows"]), reference=refs, candidate="\n".join(cand)), model)
    return {**parse_json(r["text"]), "cost_usd": r["cost_usd"], "model": model}


RECALL = """Do you know this published paper?

{citation}

If you do, state what you remember of its findings and of its data structure (the codes, categories
and themes or aggregate dimensions in its coding tables), as precisely as you can. If you do not
know it, say so; do not guess from the title.

Reply with JSON only: {{"knows_paper": true/false, "confidence": 0.0-1.0, "findings": ["..."], "themes": ["..."], "categories": ["..."]}}"""

BRIEF_ONLY = """A qualitative study will be analysed with the Gioia method. You have NOT seen the data.
From the study brief alone, predict the data structure the analysis is most likely to end with.

Research question: {research_question}
Stance: {stance}
Prior research: {prior_research}
Sensitizing concepts: {sensitizing_concepts}
Study context: {study_context}

Reply with JSON only: {{"dimensions": [{{"label": "...", "themes": ["...", "..."]}}]}}"""


def probe(study: Study, run: str, ref: dict | None, model: str | None = None) -> dict:
    """Recall and brief-only probes for one run's intent; saved where the qls site page shows them."""
    model = model or study.model
    intent = study.session(run).run["intent"]
    out = {"run": run, "model": model, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    if ref and ref.get("citation"):
        r = ask(RECALL.format(citation=ref["citation"]), model)
        out["recall"] = {**parse_json(r["text"]), "cost_usd": r["cost_usd"]}
    fields = {k: intent.get(k, "—") for k in ("research_question", "stance", "prior_research", "sensitizing_concepts", "study_context")}
    r = ask(BRIEF_ONLY.format(**fields), model)
    out["brief_only"] = {**parse_json(r["text"]), "cost_usd": r["cost_usd"]}
    d = study.gos_root / "probes"
    d.mkdir(exist_ok=True)
    (d / f"{run}.json").write_text(json.dumps({"result": out}, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def load_probe(study: Study, run: str) -> dict | None:
    f = study.gos_root / "probes" / f"{run}.json"
    return json.loads(f.read_text())["result"] if f.exists() else None


def _overlap(a: list[str], b: list[str]) -> float | None:
    """Mean best token-set similarity of each label in a to any label in b (0-100)."""
    if not a or not b:
        return None
    return round(sum(max(fuzz.token_set_ratio(_norm(x), _norm(y)) for y in b) for x in a) / len(a), 1)


def build(study: Study, run: str, judge_model: str | None = None) -> dict:
    ref = load_reference(study)
    st = load(study, run)
    segs = corpus_segments(study, run)
    loc = locate(ref, segs)
    by_seg: dict[str, list] = {}
    for r in st.rows:
        by_seg.setdefault(r.segment, []).append(r)
    evidence = []
    for r in ref["rows"]:
        l = loc[r["evidence"]]
        evidence.append({**r, **l, "run_rows": by_seg.get(l["segment"], []) if l["segment"] else []})
    located = [x for x in evidence if x["segment"]]
    distinct_located = {x["segment"] for x in located}
    coded = {x["segment"] for x in located if x["run_rows"]}
    res = {
        "run": run, "structure": st, "reference": ref, "evidence": evidence,
        "evidence_summary": {"reference_rows": len(ref["rows"]), "distinct_quotes": len(loc),
                             "located_quotes": len([v for v in loc.values() if v["segment"]]),
                             "located_passages": len(distinct_located), "coded_passages": len(coded),
                             "recall": round(len(coded) / len(distinct_located), 3) if distinct_located else None},
        "lexical": lexical(ref, st),
        "probe": load_probe(study, run),
    }
    if judge_model:
        res["judge"] = judge(ref, st, judge_model)
    pr = res["probe"]
    if pr and pr.get("brief_only"):
        predicted = [d.get("label", "") for d in pr["brief_only"].get("dimensions", [])]
        predicted_t = [t for d in pr["brief_only"].get("dimensions", []) for t in d.get("themes", [])]
        run_dims = [d.get("label") or "" for d in st.tree]
        run_themes = [x["label"] for x in _labels(st, "theme")]
        ref_themes = list(dict.fromkeys(r["theme"] for r in ref["rows"]))
        res["prior_check"] = {
            "run_dims_vs_brief_only": _overlap(run_dims, predicted),
            "run_themes_vs_brief_only": _overlap(run_themes, predicted_t),
            "reference_themes_vs_brief_only": _overlap(ref_themes, predicted + predicted_t),
            "reference_themes_vs_run": _overlap(ref_themes, run_dims + run_themes),
        }
    return res


def to_html(study: Study, b: dict) -> str:
    L = study.levels
    st: Structure = b["structure"]
    es = b["evidence_summary"]
    out = [f"<h1>Benchmark: run {e(b['run'])} vs {e(b['reference'].get('source', 'reference'))}</h1>",
           f"<p class=mut>Run research question: <b>{e(st.intent.get('research_question', ''))}</b><br>"
           f"Reference research question: {e(b['reference'].get('research_question', ''))}</p>",
           "<p class='small mut'>Evaluation only. The reference was not shown to the coding agent. Use this to judge the run, "
           "not to tune the agent towards the paper.</p>"]

    out.append("<h2>1. Evidence</h2>")
    out.append(table(["Reference rows", "Distinct quotes", "Found in these transcripts", "Passages", "Coded by the run", "Recall"],
                     [[es["reference_rows"], es["distinct_quotes"], es["located_quotes"], es["located_passages"], es["coded_passages"],
                       f"{es['recall']:.0%}" if es["recall"] is not None else "—"]], {0, 1, 2, 3, 4, 5}))
    out.append("<p class='small mut'>Quotes not found come from interviews outside this corpus (administrators, IT head, other doctors).</p>")
    rows = []
    for x in b["evidence"]:
        if not x["segment"]:
            continue
        ours = "<br>".join(" › ".join(f"<span class={c}>{e(v)}</span>" for c, v in (("d", r.dimension), ("t", r.theme), ("c", r.concept)) if v)
                           for r in x["run_rows"]) or "<span class=bad>not coded</span>"
        rows.append([f"<blockquote class=q>{e(x['evidence'][:300])}</blockquote><span class='small mut'>{e(x['segment'])} · match {x['score']}</span>",
                     f"<span class=d>{e(x['theme'])}</span> › <span class=t>{e(x['category'])}</span> › <span class=c>{e(x['code'])}</span>",
                     ours])
    out.append(table(["Reference quote (found)", "Paper: theme › category › code",
                      f"Run: {L['dimension']} › {L['theme']} › {L['concept']}"], rows))
    missing = [x for x in dict.fromkeys(y["evidence"] for y in b["evidence"] if not y["segment"])]
    out.append(f"<details><summary class=mut>{len(missing)} reference quotes not in these transcripts</summary><ul>"
               + "".join(f"<li class=small>{e(m[:200])}</li>" for m in missing) + "</ul></details>")

    if b.get("judge"):
        j = b["judge"]
        out.append(f"<h2>2. Meaning match (judged by {e(j.get('model', ''))})</h2><p>{e(j.get('summary', ''))}</p>")
        for key, name in (("themes", "Paper themes"), ("categories", "Paper categories")):
            items = j.get(key) or []
            if items:
                good = sum(1 for i in items if (i.get("score") or 0) >= 2)
                out.append(f"<h3>{name}: {good}/{len(items)} captured closely (score ≥ 2)</h3>")
                out.append(table(["Paper", "Best in run", "Score", "Why"],
                                 [[e(i.get("reference", "")), e(f"{i.get('best') or '—'} {i.get('best_label') or ''}"),
                                   f"<b class={'ok' if (i.get('score') or 0) >= 2 else 'warn' if (i.get('score') or 0) == 1 else 'bad'}>{i.get('score')}</b>",
                                   e(i.get("why", ""))] for i in items], {2}))
        if j.get("candidate_only"):
            out.append("<h3>In the run, not in the paper</h3><ul>" + "".join(f"<li>{e(x)}</li>" for x in j["candidate_only"]) + "</ul>")
    else:
        out.append("<h2>2. Meaning match</h2><p class=mut>Not run. Add --judge to have a model rate how closely the run's "
                   "themes and dimensions capture the paper's categories and themes.</p>")

    out.append("<h2>3. Label overlap (wording only)</h2><p class='small mut'>Token overlap of each paper label with the closest "
               "run label (0–100). Wording only: the judged match above is the better guide.</p>")
    for rl, gl in PAIRS:
        rows = [[e(x["reference"]), e(f"{x['match']['id']} {x['match']['label']}") if x["match"] else "—", f"{x['score']:.0f}"]
                for x in b["lexical"][rl]]
        out.append(f"<details><summary>Paper {plural(rl)} vs run {e(plural(L[gl]).lower())} ({len(rows)})</summary>"
                   + table([f"Paper {rl}", f"Closest run {L[gl].lower()}", "Overlap"], rows, {2}) + "</details>")

    pr = b.get("probe")
    out.append("<h2>4. Model priors</h2>")
    if not pr:
        out.append("<p class=mut>Not run. `grq probe` asks the model whether it knows the paper, and what structure it would "
                   "predict from the research question alone, without the data.</p>")
    else:
        rc = pr.get("recall")
        if rc:
            cls = "bad" if rc.get("knows_paper") and (rc.get("confidence") or 0) >= 0.5 else "ok"
            out.append(f"<p>Knows the paper: <b class={cls}>{e(str(rc.get('knows_paper')))}</b> (confidence {rc.get('confidence')}). "
                       + (f"Recalled themes: {e('; '.join(rc.get('themes') or []))}" if rc.get("themes") else "") + "</p>")
        bo = pr.get("brief_only") or {}
        out.append("<p>Predicted from the brief alone (no data):</p><ul>" + "".join(
            f"<li><span class=d>{e(d.get('label', ''))}</span>: {e('; '.join(d.get('themes') or []))}</li>" for d in bo.get("dimensions", [])) + "</ul>")
        pc = b.get("prior_check") or {}
        if pc:
            out.append(table(["Comparison (label overlap 0–100)", "Score"], [
                ["Run dimensions vs brief-only prediction", pc.get("run_dims_vs_brief_only")],
                ["Run themes vs brief-only prediction", pc.get("run_themes_vs_brief_only")],
                ["Paper themes vs brief-only prediction", pc.get("reference_themes_vs_brief_only")],
                ["Paper themes vs run", pc.get("reference_themes_vs_run")]], {1}))
            out.append("<p class='small mut'>If the run is about as close to the brief-only prediction as to anything grounded in the "
                       "data, the research question and the model's priors did most of the work.</p>")
    return page(f"Benchmark {b['run']}", "".join(out))


def to_json(b: dict) -> dict:
    return {k: (v if k != "structure" else {"run": v.run, "counts": v.counts}) for k, v in b.items()
            if k not in ("evidence",)} | {"evidence": [{k: v for k, v in x.items() if k != "run_rows"} |
                                                       {"run_codes": [r.dict() for r in x["run_rows"]]} for x in b["evidence"]]}


def write(study: Study, run: str, judge_model: str | None = None) -> tuple[Path, Path]:
    b = build(study, run, judge_model)
    h, j = study.out / f"benchmark_{run}.html", study.out / f"benchmark_{run}.json"
    h.write_text(to_html(study, b), encoding="utf-8")
    j.write_text(json.dumps(to_json(b), indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return h, j
