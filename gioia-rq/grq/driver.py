"""Set up the qls project and drive runs: one run per research question, same corpus.

Two ways to run the stages:
- auto: qls's own pipeline with its AI-only policy (approve all proposals, resume, next stage).
- step: run the current stage's agent sessions, then stop for the researcher. The researcher
  reviews (grq review), then `grq step` again moves the run to the next stage and continues.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from .study import Study, StudyError


def setup(study: Study, say=print) -> list[dict]:
    """qls init (once) and ingest prepared/ text. Re-ingesting unchanged text is a no-op in qls
    (same version); changed text becomes a new source version for new runs only."""
    from qls.project import Project

    if not study.prepared.exists() or not any(study.prepared.glob("*.txt")):
        raise StudyError("Nothing prepared yet. Run `grq prep` first.")
    if not (study.gos_root / "qls.toml").exists():
        Project.init(study.gos_root, f"grq_{study.name}")
        say(f"qls project at {study.gos_root}")
    p = Project(study.gos_root)
    study._project = p
    out = []
    for s in study.sources:
        f = study.prepared / f"{s['id']}.txt"
        r = p.ingest(f, s["id"], s["participant"], None, s["participant"])
        roles = ", ".join(f"{k}={v}" for k, v in r["speakers"].items()) or "no speaker labels (observation notes)"
        say(f"{r['id']} v{r['version']}: {r['segments']} quotable segments, {r['turns']} turns; {roles}")
        if s["kind"] == "interview" and "interviewer" not in r["speakers"].values():
            say(f"  ! {s['id']}: no interviewer found; add its label to speakers.interviewer in study.yaml")
        out.append(r)
    return out


def run_name(study: Study, rq_id: str, suffix: str | None = None) -> str:
    name = f"{rq_id}-{suffix}" if suffix else rq_id
    if len(name) > 40:
        raise StudyError(f"Run name {name!r} is longer than 40 characters.")
    return name


def create_run(study: Study, rq_id: str, suffix: str | None = None, question: str | None = None, say=print,
               **fields) -> str:
    """A new qls run for one research question. With `question`, a new research question is
    recorded first (gos/grq/extra_research_questions.yaml); its intent is frozen into the run."""
    p = study.project
    rq = study.add_research_question(rq_id, question, **fields) if question else study.rq(rq_id)
    name = run_name(study, rq_id, suffix)
    if any(r["id"] == name for r in p.ledger.runs()):
        raise StudyError(f"Run {name} exists. Use another --suffix, or `qls run drop {name}` in {study.gos_root}.")
    intent = rq.intent(study.base_context, study.has_observations)
    r = p.new_run(name, "gioia", intent, [s["id"] for s in study.sources], {"note": f"grq rq={rq_id}", "grq_rq": rq_id})
    say(f"Run {name}: {r['sources']} sources, research question: {intent['research_question']}")
    return name


def run_auto(study: Study, run: str, say=print) -> None:
    from qls.agent import pipeline

    study.use_provider()
    pipeline(study.project, run, calibration=study.calibration, seed=study.seed, model=study.model, say=say)


# -- step mode ----------------------------------------------------------------

def _state_file(study: Study, run: str) -> Path:
    d = study.gos_root / "grq"
    d.mkdir(exist_ok=True)
    return d / f"{run}.json"


def step_state(study: Study, run: str) -> dict:
    f = _state_file(study, run)
    return json.loads(f.read_text()) if f.exists() else {"done": []}


def _save(study: Study, run: str, st: dict) -> None:
    _state_file(study, run).write_text(json.dumps(st, indent=1))


def step(study: Study, run: str, say=print) -> dict:
    """Advance a run by one researcher-reviewed step.

    - waiting at a checkpoint: stop (answer it in grq review / qls respond, then resume).
    - current stage done and reviewed: move to the next stage.
    - otherwise: run the current stage's sessions (per interview where the method says so)
      and stop as soon as an agent checkpoints.
    """
    from qls.agent import coded_sources, run_session, schedule
    from qls.session import Session

    p = study.project
    s = Session(p, run, "reviewer:grq")
    if s.run["status"] == "waiting":
        return {"state": "waiting", "stage": s.stage(), "message": "An agent is waiting at a checkpoint: review, then resume."}
    stages = s.m.stages
    ids = [x["id"] for x in stages]
    st = step_state(study, run)
    cur = s.stage()
    if cur in st["done"]:
        if cur == ids[-1]:
            return {"state": "finished", "stage": cur, "message": "All stages done."}
        human = Session(p, run, f"human:{_user()}")
        r = human.set_stage("next", "researcher reviewed the stage (grq step)")
        if not r.get("ok"):
            return {"state": "blocked", "stage": cur, "message": r.get("error", "could not move stage")}
        cur = human.stage()
        say(f"{run}: stage -> {cur}")
    sc = schedule(stages[ids.index(cur)])
    order = sorted(s.run["config"]["sources"])
    random.Random(study.seed).shuffle(order)

    def session(task, srcs=None):
        say(f"{run}: session {task} {' '.join(srcs or [])}")
        study.use_provider()
        r = run_session(p, run, task, srcs, "agent:scholar-1", study.model)
        say(f"{run}:   exit {r['exit']}, {r.get('num_turns')} turns, cost {r.get('total_cost_usd')}")
        if r["exit"] != 0 or r.get("is_error"):
            raise StudyError(f"session {r['session']} failed; see {r['log']}")
        return Session(p, run, "reviewer:grq").run["status"] == "waiting"

    waiting = False
    if sc["run"] == "calibration":
        waiting = session(sc["task"], order[:study.calibration])
    elif sc["run"] == "per_source":
        done = coded_sources(Session(p, run, "reviewer:grq"))
        todo = [x for x in order if x not in done]
        for src in todo:
            if session(sc["task"], [src]):
                return {"state": "waiting", "stage": cur, "message": f"Checkpoint after {src}: review, then resume and step."}
        if sc.get("after") and not waiting:
            waiting = session(sc["after"], todo or order)
    else:
        waiting = session(sc["task"])
    st["done"] = sorted(set(st["done"]) | {cur})
    _save(study, run, st)
    msg = "Stage done. Review it, then `grq step` moves to the next stage." if cur != ids[-1] else "Last stage done."
    return {"state": "waiting" if waiting else "stage-done", "stage": cur, "message": msg}


def _user() -> str:
    import os

    return os.environ.get("USER", "researcher")
