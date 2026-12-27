# CampusLens Local

CampusLens answers questions about one 157-page AICTE model curriculum on a CPU laptop. It shows the source text and physical PDF pages so students can check an answer, including cases where two tables disagree. It cannot certify a university’s current rules, interpret every document layout or guarantee factual accuracy.

[Code walkthrough](docs/CODE_WALKTHROUGH.md) · [Technical report](docs/REPORT.md) · [Evaluation results](#what-was-measured)

## Start the demo

Use the main branch for V3. The historical Git tags contain the original app only. Run commands from the project root on Linux. No grading files are needed for the demo.

**One-time online setup.** Install Python 3.12 with venv and [Ollama](https://ollama.com/download). Start the Ollama app or run `ollama serve` in another terminal if the service is stopped. Allow time for Python wheels and the roughly 986 MB model download.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
ollama pull qwen2.5:1.5b
ollama list
```

**Offline launch.** Keep Ollama running locally. Using the explicit environment path avoids missing packages such as `rank_bm25` when a different Python is on PATH.

```sh
.venv/bin/python -m streamlit run v3/app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Open [localhost](http://127.0.0.1:8501). Pick the PC204 tutorial-hours sample, click **Find answer** and expand the cited row on PDF page 93. Try the combined-credit example for multiple sources and the tuition sample for a refusal. Ask “What is the meaning of the grade FF under the grade mapping?” to exercise Qwen. First use can build the index and load the model. These costs are separate from setup and per-question latency. Run one session at a time on an 8 GB laptop.

Stop the app with Ctrl+C before launching the original interface. Choose **fixed** or **section** in the radio control.

```sh
.venv/bin/python -m streamlit run src/app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

## How V3 answers

```text
PDF → PyMuPDF → labeled table rows, course details, prose and raw fallbacks
              → BM25 + entity and field ranking → up to 24 candidates
                ├─ structured facts → cited lookup, arithmetic or conflict
                └─ up to 3 excerpts → evidence check → local Qwen → validation
              → answer with physical pages, insufficient evidence or service error
```

A missing cell stays unknown. The structured path may use more than three records. The model path limits instructions, question and evidence to 1,700 UTF-8 bytes before templating. The app resolves IDs to pages and checks quotes, numbers and word overlap. A page match alone cannot establish support.

## What was measured

**Primary experiment.** V1 and V2 used identical questions in the same order, PDF, extraction, BM25 scoring, top three, threshold 3.0, two-line Answer/Source prompt and decoding. Fixed windows hold 180 words with 30-word overlap. Section mode splits at headings, indexes section and page metadata and also caps windows at 1,200 characters. Both stay within pages. The tags `v1-baseline` and `v2-ablation` differ only in the initial UI selection. The CLI specifies the mode explicitly.

**V3 is exploratory.** Failure analysis informed several changes together. The same 25 previously seen questions were run once, before release cleanup. These results cannot establish performance on unseen questions or isolate one improvement.

| Recorded telemetry | V1 fixed | V2 section | V3 |
|---|---:|---:|---:|
| Completed / execution errors | 25/25 · 0 | 25/25 · 0 | 25/25 · 0 |
| Explicit refusals, easy / hard / unanswerable | 0 / 0 / 0 | 0 / 0 / 0 | 5 / 3 / 5 |
| Mean / p95 latency (s) | 28.90 / 53.36 | 15.46 / 28.10 | 7.29 / 18.99 |
| Warm-up / load within warm-up (s) | 78.881 / 77.575 | 0.140 / 0.002 | 1.973 / 0.587 |
| Peak combined RSS (MiB) | 1790.79 | 2057.27 | 1263.96 |

Queries exclude startup. p95 uses nearest rank. RSS samples simultaneous Python and Ollama memory about every 100 ms and at boundaries. Shared pages can count twice. V1 loaded cold, V2 was resident, and V3 avoided 14 model calls. Run order and memory pressure also affect time. V2 U02 and U04 expressed missing information without triggering the parser. U05 was ambiguous.

### AI-assisted draft grades

**Personal review is pending.** The local 75-row review sheet has draft scores, notes and blank human columns. Correctness covers 20 answerable questions. The unsupported-claim rate includes refusals as zero. Page support counts only returned answers.

| Provisional measure | V1 | V2 | V3 |
|---|---:|---:|---:|
| Easy / hard correct | 9/10 · 2/10 | 7/10 · 2/10 | 5/10 · 6/10 |
| Answerable correct | 11/20 | 9/20 | 11/20 |
| Unsupported responses | 14/25 | 14/25 | 1/25 |
| Supported pages | 10/25 | 7/25 | 11/12 |

V3 refused all five unanswerable questions and **eight answerable questions**. E01, E03, E06 and H02 failed citation validation. E07 and E09 failed claim checks. H03 and H08 lacked sufficient multi-source coverage. Inspect E10’s extra wording and H10’s missing mandatory status before accepting the draft scores.

### Conversational questions

A second run used AI-assisted paraphrases of the same 25 questions. Only the wording changed. The questions were already familiar, so this measures sensitivity to phrasing. The grades below are provisional.

| Measure | V1 fixed | V2 section | V3 |
|---|---:|---:|---:|
| Answerable correct | 6/20 | 8/20 | 10/20 |
| Explicit refusals on unanswerable questions | 1/5 | 2/5 | 5/5 |
| Refusals on answerable questions | 0/20 | 2/20 | 7/20 |
| Unsupported responses | 18/25 | 13/25 | 1/25 |
| Supported pages on returned answers | 5/24 | 6/21 | 12/13 |
| Mean / p95 latency (s) | 35.99 / 47.69 | 23.46 / 46.39 | 6.63 / 18.77 |

### Failure cases and limits

- E08 fixed reported four practical hours from the credit field. V3 read P = 2 from the equivalent semester row on p27.
- H01 section retrieved three headers. V3 used the course detail on p31 and the conversion rules on p15 to calculate 5.5 credits.
- H04 section treated contents page bounds 86 and 99 as credits. V3 compared the actual totals on pp25–26 and found a seven-credit difference.

Scans need OCR. Uncertain grids fall back to excerpts. The same placeholder code XXNNN refers to several electives, so ask by title. Lexical checks can reject correct paraphrases and accept unsupported wording. Future work could add clarification for shared codes, improve multi-source coverage and evaluate on newly collected unseen questions.

## Reproduce and inspect

These checks work offline. The final command checks the release files against their SHA-256 hashes.

```sh
.venv/bin/python -m pip check
.venv/bin/python -m compileall -q src tests scripts v3
.venv/bin/python -m pytest -q
.venv/bin/python -m v3.debug "How many tutorial hours does PC204 have?"
sha256sum --quiet --check docs/release.sha256
```

The evaluation questions, reference answers, raw results and review sheets are kept separately from the public repository. The local evidence archive includes the original ungraded CSVs, summaries and per-question V3 evidence. With the full archive, use `bash scripts/verify_release.sh` to check the measured source snapshots and release files.

For a **separate reproduction** of the controlled runs, supply the original local `data/eval_questions.csv` with header `id,category,question,reference_answer,expected_pages`. Use one-based physical pages joined by pipes. Keep the order, settings and model residency consistent. The following commands create a separate destination. Grade copies before interpreting the comparison. Missing scores appear as N/A.

```sh
run_dir=$(mktemp -d outputs/repeat.XXXXXX)
.venv/bin/python -m src.eval run --questions data/eval_questions.csv --chunk-mode fixed --out "$run_dir/run_v1_fixed.csv"
.venv/bin/python -m src.eval run --questions data/eval_questions.csv --chunk-mode section --out "$run_dir/run_v2_section.csv"
.venv/bin/python -m src.eval compare --before "$run_dir/run_v1_fixed.csv" --after "$run_dir/run_v2_section.csv" --out "$run_dir/comparison.md"
```

The historical V3 command was `.venv/bin/python -m v3.run regression`. It refuses an existing result directory. Preserve that directory. The independent developer fixtures live in [v3/smoke.csv](v3/smoke.csv). Earlier [CPU probes](outputs/cpu-diagnostic.csv) and [model comparisons](outputs/dev-live-comparison.csv) are separate from the benchmark.

## Provenance and disclosure

- AICTE, 2021, [Artificial Intelligence & Data Science model curriculum](<https://www.aicte-india.org/sites/default/files/Model_Curriculum/CS%20(AIDS).pdf>). The [published reference](https://app.cochat.ai/papers/10.1145/3561833.3561843) records this URL. The publisher endpoint was unavailable during release review. The [bundled PDF](data/syllabus.pdf) is the measured input, SHA-256 `2b60b80659a47056f5465ae55fa525b6d7447fbcd3981f4d28a72b6675d83dcc`.
- Fedora, Python 3.12.16, Intel i5-4300M, four logical CPUs, 7.44 GiB usable RAM. Ollama at `127.0.0.1:11434`, `qwen2.5:1.5b` Q4_K_M, digest prefix `65ec06548149`, two threads, zero GPU layers, temperature 0, seed 42, 2,048 context tokens, 96 output tokens, 120 s HTTP timeout.
- The evaluation questions and references came from the supplied `CampusLens_Evaluation_25.csv` by format conversion. Their authorship is unverified. Codex assisted with development, tests, analysis, grading drafts and documentation. Qwen handled local generation. No grades are presented as personally certified.
