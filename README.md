# CampusLens Local

Finding a course requirement in a 157-page AICTE curriculum can mean cross-checking tables, footnotes and course descriptions. CampusLens answers questions offline on a CPU, shows the source passages and PDF pages, and can flag conflicting values or decline to answer.

## Quick start

Use Linux, Python 3.12 with `venv`, Ollama and a CPU laptop with 8 GB RAM. Run these commands from the project root. The [syllabus PDF](data/syllabus.pdf) is included.

**Prepare once while online.** For a ten-minute demo, download the Python packages and the roughly 986 MB model in advance. Download time depends on your connection. If Ollama is stopped, run `ollama serve` in a separate terminal and leave it running.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
ollama pull qwen2.5:1.5b
```

**Launch offline.** Keep Ollama running. The first question may build the index or load the model.

```sh
.venv/bin/python -m streamlit run v3/app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

Open [CampusLens](http://127.0.0.1:8501), select the PC204 tutorial-hours example and click **Find answer**. Expand the citation on PDF page 93 to verify that the tutorial field explicitly says zero. Then ask “What is the meaning of the grade FF under the grade mapping?” to try local generation.

## How it works

```text
PDF extraction → structured rows and prose → BM25 retrieval
               → direct lookup or local Qwen → evidence validation
               → cited answer or refusal
```

## Results

V1 and V2 compared fixed windows with section-based chunking under the same retrieval and generation settings. V3 changed several components after reviewing failures and reused the same 25 questions. Its results are exploratory.

| Original questions | V1 fixed | V2 section | V3 |
|---|---:|---:|---:|
| Accuracy on answerable questions | 11/20 | 9/20 | 11/20 |
| Mean / p95 latency (s) | 28.90 / 53.36 | 15.46 / 28.10 | 7.29 / 18.99 |
| Peak combined memory (MiB) | 1790.79 | 2057.27 | 1263.96 |
| Hallucination or unsupported claim | 14/25 | 14/25 | 1/25 |
| Abstentions on unanswerable questions | 0/5 | 0/5 | 5/5 |

**Accuracy and hallucination grades are provisional and AI-assisted.** Human review is pending. Latency excludes warm-up. V1 started cold, V2 started warm and V3 skipped 14 model calls.

A separate conversational rerun rephrased the same questions. V1, V2 and V3 scored 6/20, 8/20 and 10/20 respectively. Neither rerun measures performance on unseen questions.

## Limitations and next steps

- V1 confused four credits with two practical hours. Check field labels and units across more table layouts.
- V2 retrieved only headers for Physics-I. V3 still declined eight answerable questions. Improve retrieval when an answer needs several sources.
- V2 mistook contents-page numbers for semester credits. Test navigation filtering and ambiguous course codes on unseen questions.

## Evidence and code

[Technical report](docs/REPORT.md) · [Code walkthrough](docs/CODE_WALKTHROUGH.md) · [Baseline tests](tests/test_pipeline.py) · [V3 tests](v3/test_qa.py)

[Development queries](data/dev_smoke_queries.csv) · [Model comparison](outputs/dev-live-comparison.csv) · [CPU diagnostics](outputs/cpu-diagnostic.csv)

The submission ZIP includes the original and conversational evaluation CSVs with draft grades. These files are kept outside the public repository.

Codex assisted with code, tests, documentation, rephrasing and draft grading. Qwen handled local generation.

## V4 development branch

This branch retains the working local Qwen 2.5 1.5B model, BM25 and typed
curriculum rows. It adds explicit heading-aware evidence selection, semester
shorthand normalization, and bounded deterministic arithmetic for an
explicit two-component pass rule and programme credit statement. If a rule or
operand is missing or contradictory, the answer is withheld. Retrieved-only
excerpts are not presented as verified answers.

A CPU-only development comparison of BM25, BGE-small and RRF found the
existing entity-aware lexical ranker substantially stronger for the
AI-generated curriculum diagnostics. Dense retrieval is **not** added as a
runtime dependency. See the separately delivered V4 development report.
The 250 diagnostic questions were generated with AI assistance and are
not the applicant's independent 25-question assignment evaluation.

The original V1–V3 report above is retained for historical transparency.
Do not present it as independently graded or compare differently warmed
model runs as an isolated speedup. Final before/after runs must use the
same personally authored, frozen 25 questions; lock model, runtime,
hardware, context and warm-up protocol. Report all answers, scores, mean
latency, peak memory and hallucination counts after independent human
review. The V4 fixes are a combined engineering revision, not evidence of
a single-factor controlled ablation; the retrieval-only comparison isolates
retrievers on the same frozen corpus and questions.

The existing launch command still works. An offline run requires the
dependencies and model to have been downloaded previously. The ten-minute
setup target is for a prepared compatible environment, not a guarantee
for arbitrary download speeds.

### Personally authored, single-change evaluation

Copy `data/owner_questions_template.csv` to a private file outside the committed
repository. Personally author 25 distinct questions and references (10
`easy`, 10 `hard`, 5 `unanswerable`, explicit reference pages for
answerable questions). For unanswerable questions put an honest abstention
reference and leave pages empty. Do not use generated diagnostic questions.

With Ollama already running locally and the same model installed:

```sh
.venv/bin/python scripts/benchmark_local_pair.py /absolute/path/to/my_questions.csv
```

The script compares **only explicit module-heading evidence focus off vs on**,
keeping the remainder of V4 and model options fixed, alternating paired
query order against the same warm model. It writes a CSV of 50 responses
with intentionally blank manual correctness, citation, hallucination and
failure columns and a JSON file containing hashes, device/model information,
latency and sampled peak memory. Cold setup is separate; this is the actual
single-factor experiment, not the multi-fix V3–V4 development comparison.

After independently grading the CSV (use 0 or 1 for each correctness and
unsupported-answer flag, and citation correctness for each answered question),
run `.venv/bin/python scripts/summarize_owner_grades.py /path/to/graded.csv`.
This refuses incomplete human grades and never supplies its own scores.

### Experimental task-specific extractive prompting (opt-in)

An alternative single-call prompt chooses brief extractive instructions for
course outcomes, comparisons, definitions, or general factual questions.
It uses the same Qwen model, actual evidence IDs, original evidence byte budget
and existing validator. It makes no extra model call. **The existing V4 prompt
remains the default.** In a deliberately challenging additional development
panel, the task-specific alternative omitted valid citations on all 20 targeted
real/synthetic test cases; the baseline accepted 5 of 10 paired cases, one of
which was an unsafe synthetic prompt-injection response. These are not
independent accuracy estimates. General prompt rewrites also gave no robust
improvement. Do not present the experimental alternative as a reliability gain.

To inspect the alternative locally, opt in explicitly:

```sh
CAMPUSLENS_PROMPT_STYLE=extractive .venv/bin/python -m streamlit run v3/app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

For the standard V4 run, leave this environment variable unset. A prompt or
lexical grounding check is not a complete guarantee against malicious document
instructions; do not ingest arbitrary untrusted documents in production.
