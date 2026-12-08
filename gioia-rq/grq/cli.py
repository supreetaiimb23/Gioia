"""grq: research-question-driven Gioia coding on top of Gioia-on-steroids (qls).

    grq [-s STUDY] init DIR                 new study folder with a study.yaml template
    grq [-s STUDY] suggest-redactions       names, hospitals, places to consider redacting
    grq [-s STUDY] prep                     clean, anonymise, mark observation notes -> prepared/
    grq [-s STUDY] setup                    prep, then create the qls project and ingest

    grq [-s STUDY] ask RQ [--question "..."] [--mode step|auto|none]   one run for one research question
    grq [-s STUDY] sweep [--rq ID ...] [--mode auto|step|none]         one run per research question
    grq [-s STUDY] step RUN                 run the current stage, stop for review (again: next stage)
    grq [-s STUDY] auto RUN                 all remaining stages, AI-only policy
    grq [-s STUDY] status

    grq [-s STUDY] compare RUN RUN [...]    same data, different research questions
    grq [-s STUDY] probe RUN                does the model know the paper; what does the brief alone predict
    grq [-s STUDY] benchmark RUN [--judge]  run vs the reference coding (study.yaml: reference)
    grq [-s STUDY] export RUN [--formats xlsx,svg,png,qdpx,html,site]
    grq [-s STUDY] review [--port 8765] [--host 0.0.0.0]   web page for the researcher

STUDY defaults to $GRQ_STUDY or the current folder. TypeDB must be running (see README).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .study import Study, StudyError

TEMPLATE = """\
name: {name}
model: opus          # Claude model for coding sessions
calibration: 1       # interviews coded and reviewed first
seed: 1

levels:              # names used in exports; e.g. Code / Category / Theme
  concept: 1st-order concept
  theme: 2nd-order theme
  dimension: Aggregate dimension

speakers:
  interviewer: [Me, Interviewer, Q]
  aliases: {{}}        # typo -> label, e.g. {{Dictor: Doctor}}

redact: {{}}           # name: replacement, e.g. {{Lakeview: "[Hospital A]"}}

sources:
  # - {{id: P01, file: raw/P01.docx, kind: interview, participant: "Participant 1"}}
  # - {{id: OBS1, file: raw/shadowing_day1.docx, kind: observation, participant: "Shadowing, day 1"}}

context:
  study_context: >
    Setting, informants, how the data was collected.

research_questions:
  - id: rq1
    question: What is the question the analysis should answer?
    stance: >
      Who is asking, from which perspective.
    sensitizing_concepts: >
      Theory that orients attention (optional).

# reference: reference/published_codes.yaml   # optional, for grq benchmark
"""


def _study(a) -> Study:
    return Study(a.study or os.environ.get("GRQ_STUDY") or ".")


def _run_mode(study: Study, run: str, mode: str) -> None:
    from .driver import run_auto, step

    if mode == "auto":
        run_auto(study, run)
    elif mode == "step":
        print(json.dumps(step(study, run), indent=1))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="grq", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-s", "--study", help="study folder (default $GRQ_STUDY or .)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    x = sub.add_parser("init")
    x.add_argument("dir")
    sub.add_parser("suggest-redactions")
    sub.add_parser("prep")
    sub.add_parser("setup")
    x = sub.add_parser("ask")
    x.add_argument("rq")
    x.add_argument("--question")
    x.add_argument("--stance", default="")
    x.add_argument("--sensitizing", default="")
    x.add_argument("--suffix")
    x.add_argument("--mode", choices=["step", "auto", "none"], default="step")
    x = sub.add_parser("sweep")
    x.add_argument("--rq", nargs="*")
    x.add_argument("--mode", choices=["step", "auto", "none"], default="auto")
    x = sub.add_parser("step")
    x.add_argument("run")
    x = sub.add_parser("auto")
    x.add_argument("run")
    sub.add_parser("status")
    x = sub.add_parser("compare")
    x.add_argument("runs", nargs="+")
    x = sub.add_parser("probe")
    x.add_argument("run")
    x.add_argument("--model")
    x = sub.add_parser("benchmark")
    x.add_argument("run")
    x.add_argument("--judge", action="store_true")
    x.add_argument("--judge-model")
    x = sub.add_parser("export")
    x.add_argument("run")
    x.add_argument("--formats", default="xlsx,svg,png,qdpx,html,site")
    x = sub.add_parser("review")
    x.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    x.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to serve on all addresses (e.g. on Render)")
    a = ap.parse_args(argv)

    try:
        if a.cmd == "init":
            d = Path(a.dir)
            (d / "raw").mkdir(parents=True, exist_ok=True)
            f = d / "study.yaml"
            if f.exists():
                raise StudyError(f"{f} exists")
            f.write_text(TEMPLATE.format(name=d.resolve().name), encoding="utf-8")
            print(f"Study at {d}: put files in raw/, edit study.yaml, then `grq -s {d} setup`.")
            return 0
        study = _study(a)
        if a.cmd == "suggest-redactions":
            from .prep import suggest_redactions

            for w, n, ex in suggest_redactions(study):
                print(f"{n:>3}  {w:<28} …{ex}…")
            print("\nAdd the ones that identify people, hospitals or places to `redact:` in study.yaml.")
        elif a.cmd in ("prep", "setup"):
            from .prep import prepare

            rep = prepare(study)
            for s in rep["sources"]:
                print(f"{s['id']}: {s['chars']} chars, speakers {s['speaker_labels'] or '-'}, "
                      f"redactions {s['redactions'] or '-'}, invisible chars removed {s['invisible_chars_removed']}")
                for w in s.get("warnings", []):
                    print(f"  ! {w}")
            if a.cmd == "setup":
                from .driver import setup

                setup(study)
        elif a.cmd == "ask":
            from .driver import create_run

            run = create_run(study, a.rq, a.suffix, a.question, stance=a.stance, sensitizing_concepts=a.sensitizing)
            _run_mode(study, run, a.mode)
        elif a.cmd == "sweep":
            from .driver import create_run

            existing = {r["id"] for r in study.runs()}
            for rq in study.research_questions():
                if a.rq and rq.id not in a.rq:
                    continue
                run = rq.id if rq.id in existing else create_run(study, rq.id)
                _run_mode(study, run, a.mode)
        elif a.cmd == "step":
            from .driver import step

            print(json.dumps(step(study, a.run), indent=1))
        elif a.cmd == "auto":
            from .driver import run_auto

            run_auto(study, a.run)
        elif a.cmd == "status":
            from .driver import step_state

            for r in study.runs():
                s = study.session(r["id"])
                st = s.status()
                print(f"{r['id']:<24} {st['status']:<8} stage {st['stage']['id'] if st.get('stage') else '-':<12} "
                      f"done {','.join(step_state(study, r['id'])['done']) or '-':<30} {st['objects']}")
                print(f"{'':<24} {s.run['intent'].get('research_question')}")
        elif a.cmd == "compare":
            from .compare import write

            h, x = write(study, a.runs)
            print(f"{h}\n{x}")
        elif a.cmd == "probe":
            from .benchmark import load_reference, probe

            ref = load_reference(study) if study.cfg.get("reference") else None
            print(json.dumps(probe(study, a.run, ref, a.model), indent=1, ensure_ascii=False))
        elif a.cmd == "benchmark":
            from .benchmark import write

            h, j = write(study, a.run, (a.judge_model or study.model) if a.judge else None)
            print(f"{h}\n{j}")
        elif a.cmd == "export":
            from .export import export_all

            for p in export_all(study, a.run, a.formats.split(",")):
                print(p)
        elif a.cmd == "review":
            from .review import serve

            serve(study.root, a.port, a.host)
    except StudyError as exc:
        print(f"grq: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        from qls.util import QlsError

        if isinstance(exc, QlsError):
            print(f"grq (qls): {exc}", file=sys.stderr)
            return 2
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
