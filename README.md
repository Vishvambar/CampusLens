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
