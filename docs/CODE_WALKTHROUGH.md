# Reading CampusLens

Start with [V3’s answer function](../v3/qa.py) and follow just one branch. The two key objects are a **record** (a source excerpt, physical page, optional fields and context) and a **query** (the question plus the entities and fields the parser recognized). An ID like R383 identifies a record in this index. E1 identifies a source within one answer. The app assigns the page from that source.

## Trace a question by hand

Run `.venv/bin/python -m v3.debug "How many tutorial hours does PC204 have?"` from the root. For the bundled PDF the release check produced the following sequence.

1. The parser sees code PC204 and requests the tutorial field.
2. Search finds R383, a detail record on physical page 93. Its text contains `4 (L: 3, T: 0, P: 2)`.
3. The structured resolver reads the string `"0"` for tutorial hours. A missing cell would have no key. The four is the credit count.
4. The resolver assigns E1. The returned answer includes `tutorial hours: 0 [E1, p. 93]`. This path needs no language model. The UI can show the original excerpt.
5. For a prose question, the debug command stops before calling Qwen. An empty generated answer in that mode can mean the evidence passed the preliminary checks and generation was deliberately skipped.

## V3 file map

### [extract.py](../v3/extract.py) · PDF to records

- `clean(s)` collapses whitespace. `lines(page)` yields each text line and vertical midpoint in document order. `heading(text)` finds the last plausible label above a grid.
- `table_rows(cells, context, prior)` returns indexed rows and an optional continuing schema. Column names must map unambiguously. A headerless continuation needs a matching width and safe page context. A bad numeric column can invalidate the whole parse. Preserve the grid text when that happens.
- `detail_fields(match, text)` extracts named values from vertical course forms. `windows(raw, limit)` splits prose near a sentence or line boundary, retaining a short tail within a block.
- `extract(path)` reads the PDF, counts repeated margins once per page, separates navigation, grids and prose, and returns records. Its local `add(...)` stores evidence, header origin, printed label, physical page and searchable text together. Table labels aid search. Inspect the excerpt and header to verify the actual cells.
- `load_records()` reuses the index only when PDF bytes, extractor source and PyMuPDF version match. Otherwise it rebuilds the cache. Unreadable PDFs raise errors.

### [retrieve.py](../v3/retrieve.py) · query to ranked records

- `norm(s)` simplifies spelling and punctuation. `terms(s)` filters common words and normalizes selected synonyms. `code(s)` removes spaces and hyphens and uppercases the code. `identity(fields)` prefers a recognized code, otherwise uses the title. A placeholder such as XXNNN lacks digits and cannot uniquely identify a course.
- `semester(s)` normalizes one number, ordinal or Roman label. `semesters(q)` returns distinct mentions in order. `attributes(q)` lists the requested fields. `Query.__init__(question, titles)` combines these with recognized titles, filters, comparison flags and parts of the question. `has_module(q, text)` checks for a requested unit heading.
- `Index.__init__(records)` builds the BM25 index and title/category maps. `search(question, limit)` returns the query and up to 24 candidates with raw scores and named adjustments. Exact entities, fields and semesters matter. Navigation is isolated. The best matches for requested entities and semesters and relevant conversion rates get slots before the limit. A truncated filter prevents a partial total.
- `Index.passages(q, ranked, k)` selects up to three model passages. Local `coverage(record)` identifies the question parts a candidate covers. `priority(record)` adds nine points per uncovered part during selection. `overlaps_selected(hit, selected)` screens same-entity passages sharing over 85% of the shorter term set. This favors diversity but may drop useful repeated text.

### [structured.py](../v3/structured.py) · explicit facts and arithmetic

- `numeric(value)` accepts only plain numbers as Decimal values. `fmt(value)` prints without unnecessary trailing zeroes. `conflict(label, facts, cite)` reports distinct values with sources and a difference when two numbers permit it.
- `conversion(rows, ranked, cite)` multiplies the recorded hours by unambiguous credit rates. Missing or conflicting inputs stop the calculation. `course_records(q, ranked, key)` scopes a course to requested semesters while retaining eligible undated details for disagreement checks.
- `resolve(q, ranked)` returns an answer, cited records and reason, or None when the question belongs on the prose path. It groups operands, checks completeness and units, then performs supported sums or differences. Local `cite(row)` reuses the first assigned evidence number. `refuse(reason)` returns an empty answer with a reason. An explicit refusal ends the structured path, so Qwen cannot guess missing operands.

### [qa.py](../v3/qa.py) · model path and validation

- `answer(question, index, retrieval_only)` orchestrates retrieval, structured lookup, the evidence gate and optional generation. It returns timings, route, displayed and raw replies, candidates, shown passages and citations. Service failures are distinct from abstentions.
- `passages(q, selected)` builds a byte-bounded prompt and the exact text available for checking. Its local `snippet(pos)` clips at a word boundary and `relevance(s)` rewards matching words and codes. Long excerpts can lose context.
- `sentences(text)` splits evidence into smaller parts. `supports_percentage(topic, parts)` checks proximity to the requested topic and excludes some exam-mark matches. `evidence_gap(q, hits)` returns a reason for missing entities, attributes, numbers or question parts, or an empty string to proceed. A minimum pass percentage cannot establish an attendance threshold.
- `call(prompt)` posts to loopback Ollama and checks completion and response shape. `missing_response(s)` recognizes the explicit refusal marker and simple natural refusals. It avoids treating an entire qualified answer as a refusal.
- `validate(raw, hits, q)` checks bracketed IDs, rejects model-supplied pages and checks sufficiency again on the cited subset. Double-quoted spans must occur in the shown support. Numbers must appear in the cited text and match typed values where available. Negation, at least 65% content-term overlap and overlap with each cited passage are additional checks. These rules can miss semantic errors or reject valid paraphrases. Only then are physical pages appended.

### Interface, evaluation and inspection

- [app.py](../v3/app.py) uses `get_index(modified)` to cache the index by PDF modification time. `status()` checks local model availability. The Streamlit body submits a question and separates retrieved-only text, citations, refusals and errors.
- [run.py](../v3/run.py) uses `sha(path)` to fingerprint inputs. `severe_pressure()` checks memory stalls and available RAM. `safe_to_continue(meta)` waits in ten-second intervals for up to a minute. `run(regression)` chooses the input and an exclusive directory, warms up once, writes CSV and JSONL rows, and calls local `checkpoint()` to replace the summary atomically. `result_row(source_row, result, sample)` packages one CSV row. `summarize(rows)` computes counts, means and nearest-rank p95.
- [debug.py](../v3/debug.py) is a command-line entry point for retrieval without HTTP. [replay.py](../v3/replay.py) exposes `replay()` to reconstruct both historical rankings from the saved caches. It writes derived logs. The old files independently confirm winning scores and cited ID/page pairs only.

## Frozen implementation and supporting files

| File | Functions and purpose |
|---|---|
| [src/extract.py](../src/extract.py) | `extract_pages` maps physical pages to text. `sections` yields heading blocks. `windows` yields overlapping spans. `chunk_pages` attaches IDs and optional section prefixes. `load_chunks` caches each mode. |
| [src/retrieve.py](../src/retrieve.py) | `tokenize` filters words. `Index.__init__` indexes chunks and headings. `search` ranks by BM25 plus code and heading bonuses, then labels the top three. |
| [src/generate.py](../src/generate.py) | `generate` sends the two-line prompt and returns Ollama JSON. `answer` applies the 3.0 threshold, checks IDs and resolves pages. V3 imports the same model, endpoint, settings and timeout. |
| [src/eval.py](../src/eval.py) | `rss` measures Python and Ollama. `monitor` starts a sampling thread with local `sample` and `loop`. `read` loads rows, `timing` aggregates latency and `warmup` measures startup. `run` writes results. `rate` handles missing grades, `metrics` combines scores and telemetry, and `compare` checks matching input rows before writing Markdown. |
| [src/app.py](../src/app.py) | `get_index(mode, modified)` caches each chunker. `status` checks Ollama. The radio control selects fixed or section. |
| [scripts/derisk_check.py](../scripts/derisk_check.py) | Historical `benchmark` returns a hardware readiness flag after live inference. `inspect_pdf` compares parser previews. Local `table_score` ranks pages by header and numeric content. These probes are outside the release checks. |

The [original tests](../tests/test_pipeline.py) cover the frozen pipeline. V3 adds [table fixtures](../v3/test_extraction.py), [QA and transport checks](../v3/test_qa.py) and [UI, checkpoint and real-grid tests](../v3/test_integration.py). Package initializers are empty.

## Release changes and evidence

| Before | After |
|---|---|
| Nested comprehensions counted margins and checked grid numbers. | Explicit loops make one count per page and grid rejection visible. |
| Selection built whole match lists for the first item and nested duplicate logic inside ranking. | Stop at the first sorted match, keep slot reservation order and test overlap separately. |
| One resolver mixed semester scoping and arithmetic with Boolean indexing for the winner. | A course-record helper isolates scoping. An explicit comparison handles ties and differences. |
| A nested percentage expression and compact tuple assignments obscured routing. | Topic validation and distinct structured, gate and model branches show why the app refuses. |
| CSV formatting was embedded in the evaluation loop. | A row builder keeps evidence serialization separate from checkpointing. |

The scores, prompts, cutoffs and output fields were retained. The historical verification script in the local results archive hashes source bytes. [verify_release.sh](../scripts/verify_release.sh) gives it a temporary view of the five archived pre-cleanup modules and checks the current [release hashes](release.sha256) separately. Run from the root with the local evidence package. No model is called. The release checks compare all extracted records, six developer retrieval traces and prompts, and CSV serialization from saved evidence. They do not establish identical future model output.
