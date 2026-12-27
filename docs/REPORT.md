# CampusLens Local · technical report

27 December 2026 · AICTE AI & Data Science curriculum · Fedora CPU run

**The main experiment compares fixed and section chunking.** Both answered every question, including all five marked unanswerable. V3 declined those five and eight of the 20 answerable questions. It avoided 14 model calls, but its stricter checks also discarded potentially useful answers. **Accuracy, hallucination rate and citation support are pending manual review for all three runs.**

## Primary experiment

The two tags differ only in the default UI selection. The CLI used explicit modes for the same ordered 10 easy, 10 hard and 5 unanswerable questions. V1 used page-local 180-word windows with 30-word overlap. V2 used heading boundaries and section metadata with a 180-word or 1,200-character cap. Both used the same text extraction, BM25Okapi ranking code, course and heading bonuses, top three, threshold 3.0, two-line Revision 2 prompt, citation parser and decoding settings.

| Recorded measure | V1 fixed | V2 section |
|---|---:|---:|
| Completed / execution errors | 25 / 0 | 25 / 0 |
| Explicit abstentions, easy / hard / unanswerable | 0 / 0 / 0 | 0 / 0 / 0 |
| Any / all expected pages in top three, out of 20 | 19 / 15 | 17 / 14 |
| Mean / p95 query time, seconds | 28.90 / 53.36 | 15.46 / 28.10 |
| Warm-up / model load, seconds | 78.881 / 77.575 | 0.140 / 0.002 |
| Peak combined RSS, MiB | 1790.79 | 2057.27 |

V1 started cold and V2 with the model resident. Warm-up is excluded from query latency. Run order, caching and system pressure preclude attributing the timing difference solely to chunking. The original logs lack separate retrieval and generation timings. Section U02 and U04 express missing information in prose and U05 is ambiguous. None triggered the frozen abstention parser. The pre-existing AI-assisted counts of 11/20 and 9/20 are provisional annotations only. Do not treat them as human findings.

## Exploratory V3

The same 25 questions had already informed the failure analysis. This single post-hoc diagnostic changed extraction, retrieval, routing, prompting and validation together. It cannot establish held-out accuracy or isolate any one change. The saved run spans 20:25:03–20:28:10 IST.

| Recorded measure | V3 |
|---|---:|
| Completed / execution errors / answers returned | 25 / 0 / 12 |
| Explicit abstentions, easy / hard / unanswerable | 5 / 3 / 5 |
| Structured / stopped by evidence check / Qwen | 8 / 6 / 11 |
| Query model calls / avoided, excluding warm-up | 11 / 14 |
| Mean / p95 wall time, seconds | 7.289 / 18.993 |
| Mean / p95 retrieval and routing, seconds | 0.0093 / 0.0238 |
| Mean / p95 generation and validation, seconds | 7.279 / 18.985 |
| Cached index / warm-up / model load, seconds | 0.073 / 1.973 / 0.587 |
| Peak combined RSS, MiB | 1263.96 |

One structured request also declined. There were five missing-attribute and two incomplete multi-source refusals, four invalid citations and two unsupported claims. Stage means include zero generation time on skipped calls. Percentiles use nearest rank and do not add. Peak RSS samples simultaneous Python and Ollama processes at boundaries and approximately every 100 ms. Shared memory can count twice and brief spikes can be missed. A short load and skipped generations limit speed comparisons.

### Retrieval and evidence

The replay matched all 50 winning scores and all 50 recorded citation ID/page mappings. Fixed and section logs reconstruct the other ranks from saved chunks. Historical uncited ranks were never recorded independently. Page matches use one-based physical PDF pages. “All” requires every listed page.

For V3, the first three ranked candidates hit any expected page on 19/20 and all on 16/20. The final passages, including those displayed on refusals, reached 18/20 and 15/20 respectively. An expected-page excerpt of at least ten whitespace-separated words appeared on 19/20 fixed, 16/20 section, 17/20 V3 ranked and 16/20 V3 selected. This length check flags some tiny fragments but can penalize short complete rows. It measures neither factual support nor accuracy. Short quotes below collapse whitespace.

| Failure and observed evidence in rank order | Interpretation and actual V3 outcome |
|---|---|
| **E08 fixed** · chunks 39/p27, **239/p116 cited**, 25/p18. The answer says “4 weekly practical hours.” The cited detail reads “Number of Credits : 4 (L: 3, T: 0, P: 2)”. | The generator returned the credit value although P was explicit. Column confusion is a plausible mechanism. V3 read the practical field as 2 from the p27 row, a valid alternate source outside the annotated p116. |
| **H01 section** · **114/p25 cited**, 126/p26, 136/p26. All three contain only “Course Title Weekly Hours L T P C 1”. The output calls Physics-I a “3-credit course”. | The split omitted the course and rate values. The model’s internal reasoning is unknown. V3 used p31 and three rates on p15 to compute 3×1 + 1×1 + 3×0.5 = 5.5 credits. |
| **H04 section** · 384/p89 “SEMESTER IV”, **19/p11 cited** “Semester IV 86 99 7”, 337/p75 “SEMESTER III”. The answer reports 99 versus 86 credits. | Those numbers are contents page bounds. No retrieved passage shows credit totals. V3 suppressed navigation and compared 27.5 on p25 with 20.5 on p26, reporting 7 more credits in III. |

Two additional checks illustrate the trade-off. For U01, both baselines used “The overall pass percentage is 40%.” on p72 to assert a minimum attendance percentage. V3 declined before inference. For H09, V3 showed both conflicting Project II values, 7 on p27 and 7.5 on p125. Conversely, E01’s raw V3 reply mentioned 163 credits but lacked a source ID, so the user saw a refusal. These examples describe the outputs without assigning grades.

## Implementation and limits

- Visual checks included pp17–18, 25–27 and 116. PyMuPDF table detection preserved the inspected multiline titles and continuation columns more reliably than the pdfplumber previews. Prose stays in document order. Repeated margins and navigation are filtered for ordinary searches. Physical page, printed label, raw excerpt and header page remain available. The cache holds 104 course rows, 62 details, 17 totals, 8 categories, 4 rates, 314 prose, 13 navigation and 26 fallback records. Uncertain grids remain excerpts. Missing cells are unknown. Scans need OCR.
- BM25 plus entity, semester and attribute matches ranks up to 24 candidates. Diversification and deduplication select up to three for Qwen. A conservative 1,700-byte input allowance covers instructions, question and excerpts before chat templating. It can truncate useful context. Deterministic arithmetic can cite more than three records. The system checks source IDs, quoted spans and typed numbers where possible. String overlap cannot prove entailment, and unsupported phrasing can evade the checks. Malformed source IDs, service errors, timeouts, bad JSON and unreadable PDFs have separate tests.
- The local app labels V3 experimental. Reviewers can inspect cited and uncited excerpts separately. Multi-part phrasing, irregular grids and missing brackets can cause refusals. Calculated answers can have awkward punctuation. This is a research prototype.

## Reproduction and review

See the [setup and evaluation commands](../README.md) and [code walkthrough](CODE_WALKTHROUGH.md). The original V3 run preceded the readability cleanup. The conversational rerun used the release code. Both used the same model and decoding settings. The [conversational results](../README.md#conversational-questions) are reported separately.

The 53 offline tests cover both implementations. Raw runs, reference answers and individual review sheets remain in the local archive. Codex assisted with implementation, tests, documentation, the conversational rewrite and draft grading. Qwen handled local inference. Personal review is pending.
