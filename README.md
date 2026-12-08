# gioia-rq

**Gioia coding driven by your research question.** Give it interview transcripts and a research
question; AI agents build the Gioia data structure (1st-order concepts → 2nd-order themes →
aggregate dimensions) with every quote checked against the transcript. Ask a different question
about the same transcripts and you get a different coding, side by side.

Built on [Gioia-on-steroids](https://github.com/Samuli1337/gioia-on-steroids) (GOS), which runs the
agents and enforces the method. This repo adds everything around it: data prep, one run per research
question, comparison, benchmarking against a published coding, exports, and a review page.

## How it works

```mermaid
flowchart LR
    A[Transcripts<br/>Word · PDF · text · RTF] --> B[Prep<br/>fix speakers, anonymise]
    B --> C[GOS project]
    Q1[Research question 1] --> R1[Run 1]
    Q2[Research question 2] --> R2[Run 2]
    C --> R1 & R2
    R1 & R2 --> V[Review page<br/>approve · revise · answer]
    R1 & R2 --> X[Compare runs]
    R1 --> E[Excel · figure · MAXQDA]
    R1 --> K[Benchmark vs paper]
```

1. **Prep**: cleans transcripts (speaker labels, typos, invisible characters) and replaces names of
   people, hospitals and places before anything reaches a model.
2. **One run per research question**: each question is frozen into its own run. The agents code
   interview by interview, propose a codebook, and stop at checkpoints for you.
3. **Review**: on a local web page you approve or reject proposals, revise or reject concepts and
   themes, and answer the agents' questions.
4. **Compare**: which passages each question made relevant, the structures side by side, and the
   same quote coded differently under each question.
5. **Export and benchmark**: Excel in a paper-appendix layout, the Gioia figure, a MAXQDA/ATLAS.ti/NVivo
   project, and a score against a published coding table.

## Setup (macOS)

You need Python 3.11+, Homebrew, and [Claude Code](https://claude.com/claude-code) logged in
(`claude`, then `/login`): GOS runs its agents through it.

```bash
git clone --recurse-submodules https://github.com/supreetaiimb23/Gioia
cd Gioia
brew install typedb
python3 -m venv .venv
.venv/bin/pip install -e ./gioia-on-steroids -e "./gioia-rq[dev]"
scripts/typedb.sh &          # the database GOS uses; leave it running
```

## Your first study

```bash
.venv/bin/grq init studies/my-study      # creates study.yaml and raw/
```

Put the transcripts in `studies/my-study/raw/` and edit `study.yaml`:

```yaml
speakers:
  interviewer: [Me]                      # how the interviewer is labelled in the transcripts
redact:
  Real Hospital: "[Hospital A]"          # hidden before any text reaches a model
sources:
  - {id: P01, file: raw/P01.docx, participant: "Doctor 1 (ENT)"}
research_questions:
  - id: rq-power
    question: How does HIT interact with the reproduction of doctors' social standing?
    sensitizing_concepts: Bourdieu's field, habitus, capital
  - id: rq-workflow
    question: How does the EMR change doctors' everyday clinical work?
```

A full example is in [`studies/example/study.yaml`](studies/example/study.yaml). Then:

```bash
export GRQ_STUDY=studies/my-study
.venv/bin/grq suggest-redactions          # names you may have missed
.venv/bin/grq setup                       # prep + load the transcripts
.venv/bin/grq sweep --mode step           # start one run per research question
.venv/bin/grq review                      # open http://127.0.0.1:8765
```

On the review page, each run shows its current stage. Click **Run stage**, review what the agents
did, then click again to move on: calibration → 1st-order concepts → themes → dimensions → revision.
Use `--mode auto` instead to run every stage without stopping. In auto mode every proposal is approved.

## Commands

| What you want | Command |
|---|---|
| Ask a new research question | `grq ask rq-new --question "..."` |
| Run the next stage of a run | `grq step RUN` |
| Run all stages, no stops | `grq auto RUN` |
| See all runs | `grq status` |
| Compare research questions | `grq compare RUN RUN` |
| Excel, figure, MAXQDA, report | `grq export RUN` |
| Score against a published table | `grq benchmark RUN --judge` |
| Check what the model already knows | `grq probe RUN` |

Outputs go to `studies/<name>/out/`.

## Outputs

| File | What it is |
|---|---|
| `RUN_data_structure.xlsx` | Evidence → concept → theme → dimension, plus codebook and memos |
| `RUN_gioia.svg` / `.png` | The data structure figure for a paper |
| `RUN.qdpx` | REFI-QDA project: open in MAXQDA, ATLAS.ti or NVivo with the coding on the transcripts |
| `RUN_report.html`, `RUN_site.html` | GOS's report and full interactive record of the run |
| `compare_*.html` / `.xlsx` | Research questions compared on the same data |
| `benchmark_RUN.html` | Run vs a published coding: shared quotes, meaning match, model priors |

## Any document works

Upload files on the review page (**Sources → Upload**) or list them in `study.yaml`. Accepted:
`.docx`, `.pdf` (with a text layer), `.txt`/`.md` (any encoding), `.doc`, `.rtf`, `.odt`, `.html`.

Speaker labels are found automatically: `Name:`, `**Name:**`, `[00:01:02] Name:`, `Q:`/`A:`, a label
on its own line with a timestamp, and Word tables. Rare labels that look like typos of a common one
(`Dictor` → `Doctor`) are merged. The interviewer is taken from `speakers.interviewer`, else a usual
name (Me, Interviewer, Q, Researcher…), else whoever asks the most questions. Anything uncertain
shows as a warning on the page and in `grq prep`, so you can fix `study.yaml` before coding.

## Deploy on Render

The repository has a `Dockerfile` and a `render.yaml` Blueprint: one container runs TypeDB, Claude Code
and the review page, with everything stored on a disk at `/data`.

1. On Render: **New → Blueprint**, connect this repository.
2. Fill in `GEMINI_API_KEY` (from aistudio.google.com). The Blueprint codes with Gemini 2.5 Pro.
3. Deploy. The service needs a paid instance (Starter) because of the disk.

Then open the service URL, upload transcripts, add **Names to hide**, and ask a research question.
The page has no login: anyone with the URL can see the transcripts and start runs on your API key.
Transcripts are stored on Render and the redacted text goes to Anthropic: check that your ethics
approval allows both.

To use Claude on Render instead, set `GRQ_PROVIDER=claude`, `GRQ_MODEL=opus` and `ANTHROPIC_API_KEY`.

On the server, `.doc` files are not read (save as `.docx`); `.rtf`, `.odt` and `.html` go through pandoc.

## Claude or Gemini

Coding runs on Claude by default, through Claude Code. To use Gemini, put `provider: gemini` in
`study.yaml` (or set `GRQ_PROVIDER=gemini`) and set `GEMINI_API_KEY`. The model is `gemini-2.5-pro`
unless `model:` or `GRQ_GEMINI_MODEL` names another Gemini model.

Gemini sessions go through `grq-gemini-agent`, which talks to the same GOS tool server as Claude Code,
so the method's rules, quote checks and checkpoints are the same. GOS was built and tuned with Claude;
check Gemini's coding on a calibration interview before a full run. On Google's free tier your
inputs may be used to improve Google's products: use a paid-tier key for interview data.

## Good to know

- **Observation notes** (shadowing, field notes): add them with `kind: observation`. They can be cited
  as evidence but are marked as the researcher's notes, not an informant's words.
- **Naming the levels**: set `levels` in `study.yaml`, e.g. Code / Category / Theme.
- **Benchmarks are evaluation only.** The reference table is never shown to the agents. Run
  `grq probe` first: if the model already knows the published paper, a close match proves little.
- **Privacy**: study folders are git-ignored. Redacted text is sent to Anthropic's API through Claude
  Code; check what your ethics approval allows.

## Tests

```bash
scripts/typedb.sh &
cd gioia-rq && ../.venv/bin/python -m pytest -q
```

End-to-end on a small synthetic study, with no model calls.

## Credits

[Gioia-on-steroids](https://github.com/Samuli1337/gioia-on-steroids) (Apache-2.0) does the coding.
Method: Gioia, Corley & Hamilton (2013), *Organizational Research Methods* 16(1).
