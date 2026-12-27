# CampusLens Local

Ask questions about the bundled 157-page AICTE AI & Data Science curriculum. Every displayed citation links a retrieved evidence ID to a physical PDF page. The inspector shows the original extracted text, including line breaks. Printed page labels can differ.

## Run locally

Use Python 3.10+ (3.12 recommended), [Ollama](https://ollama.com/download) and a CPU laptop with 8 GB of RAM. Start the Ollama app or run `ollama serve` in another terminal if needed. Once online, run `ollama pull qwen2.5:1.5b`. The model is about 986 MB. Allow extra time for a first download on slow connections. No compiler or API key is needed.

From the repository root on Linux or macOS, run these four commands.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --only-binary=:all: -r requirements.txt
python -m streamlit run src/app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

On Windows PowerShell use `py -3.12 -m venv .venv` and `.venv\Scripts\Activate.ps1` for the first two commands. Open [localhost](http://127.0.0.1:8501), select a mode, click a sample, then **Find answer**.

## Offline check

With the model installed and Ollama running, turn Wi-Fi off. From the activated environment, run the following. The tests mock HTTP. The hardware check and smoke runs use real local inference.

```sh
python -m compileall -q src tests scripts
pytest -q
python scripts/derisk_check.py
```

Review three table previews, quantization, wall time and RSS. Stop if the short response exceeds 25 seconds or the source rows are unreadable. Then try the four development questions and launch the UI.

```sh
python -m src.eval run --questions data/dev_smoke_queries.csv --chunk-mode fixed --out outputs/dev/fixed.csv
python -m src.eval run --questions data/dev_smoke_queries.csv --chunk-mode section --out outputs/dev/section.csv
python -m streamlit run src/app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

## Pipeline

```text
syllabus.pdf -> PyMuPDF in document order -> page-local chunks -> BM25 index
                                                                  |
question -> tokenize and preserve course codes -> rank top 3 <-----+
                                                     |
                            low evidence -> abstain  |
                                                     v
                              local Qwen -> validate IDs -> answer + PDF pages
                                         -> abstain if insufficient or invalid
```

- Fixed windows contain up to 180 words with 30 words of overlap. Section mode detects academic headings, adds page and section metadata for indexing and caps long sections at 180 words or 1,200 characters. Neither mode crosses pages. The cache in `outputs/` is keyed by PDF and extractor content.
- PyMuPDF preserves course rows in document order on the inspected pages 17, 18 and 25. Coordinate sorting and pdfplumber interleave some cells. The previews are heuristic, so inspect the PDF for ambiguous rows.
- Both modes use BM25Okapi defaults, a course-code IDF bonus and heading matches. The CSV reports the boosted ranking score. The inspector shows raw BM25. The threshold is 3.0. A zero-overlap or weak match makes no model request.
- Both modes send verbatim excerpts to Qwen2.5 1.5B Q4_K_M via loopback. Settings are two CPU threads, zero GPU layers, temperature 0, seed 42, 2,048 context tokens, 96 generated tokens maximum and a 120-second HTTP timeout. The model can return `INSUFFICIENT_EVIDENCE`. Only valid [E1], [E2] or [E3] IDs resolve to pages. Missing or invalid citations cause abstention.
- Lexical search can miss paraphrases. Scans require OCR. Long passages can exceed the context budget. A valid page ID does not prove the passage supports every claim. Verify answers manually.

## Frozen comparison

Both tags contain both chunkers. The only difference is the initial Streamlit selection. `v1-baseline` opens in fixed mode and `v2-ablation` opens in section mode. The CLI always requires an explicit mode. Both use the same Revision 2 prompt requesting an `Answer` line and a `Source` line.

- [Development results](outputs/dev-live-comparison.csv) contain the 16 recorded Revision 2 responses for four smoke queries across two models and two modes. Latency excludes warm-up. `valid_id` checks whether citation IDs resolve to retrieved passages. It does not grade factual support. With the selected 1.5B model, fixed passed 3/4 and section passed 4/4. Fixed D1 reported 23 credits as the course count. Page 17 lists five courses. Both modes abstained on D4 before generation.
- [CPU diagnostics](outputs/cpu-diagnostic.csv) record nine earlier hardware probes on an i5-4300M with 7.44 GiB RAM. The short probes used 43 input tokens and the RAG probes used 618. Check `cached` before comparing speeds. The repeated warm request reused 617 tokens. `total_s` comes from Ollama, `wall_s` measures client elapsed time, and `tok_s` measures decoding. RSS is in MiB and swap activity is system-wide.

These four development questions informed prompt selection. Report accuracy on the separately authored benchmark.

## Human benchmark

Create your own `data/eval_questions.csv` with this exact header and 10 easy, 10 hard and 5 unanswerable rows. Use physical PDF page numbers separated by pipes. Leave references empty where appropriate.

```csv
id,category,question,reference_answer,expected_pages
```

Use the same PDF, machine, model warmth and question order in both runs. Change only chunking.

```sh
python -m src.eval run --questions data/eval_questions.csv --chunk-mode fixed --out outputs/run_v1_fixed.csv
python -m src.eval run --questions data/eval_questions.csv --chunk-mode section --out outputs/run_v2_section.csv
```

Grade both CSVs in place. Enter 1 or 0 for correctness on answerable rows (0 for abstentions), hallucination on all rows (0 for abstentions), and page support on answered rows. Use `failure_note` for qualitative observations. A missing required grade yields N/A for that metric. Keep the matching `run_fixed_summary.json` and `run_section_summary.json` beside the CSVs. Use a new directory for a repeat experiment to protect existing grades and summaries.

```sh
python -m src.eval compare --before outputs/run_v1_fixed.csv --after outputs/run_v2_section.csv --out outputs/before_after_report.md
```

The runner first issues a one-token warm-up with the same model and CPU settings. The summary records its wall time and Ollama load duration separately under `startup`. A resident model can make this step much faster. To measure a cold start, run `ollama stop qwen2.5:1.5b` before each benchmark. Latency covers retrieval and generation, including abstentions, and excludes indexing and warm-up. p95 uses nearest rank. RSS is sampled at query boundaries and every 100 ms during indexing, warm-up and questions. The combined peak is the largest simultaneous Python plus Ollama RSS, including runner child processes. Figures use MiB despite the CSV suffix. Shared pages may count twice, brief spikes may be missed and unrelated Ollama jobs may inflate results. Close other model sessions before measuring.
