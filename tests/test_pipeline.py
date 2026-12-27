import csv
import json
from unittest.mock import Mock

import pytest

from src import generate
from src.eval import FIELDS, compare, run
from src.extract import chunk_pages, extract_pages, load_chunks
from src.retrieve import Index, tokenize


@pytest.fixture(autouse=True)
def post(monkeypatch):
    mock = Mock(side_effect=AssertionError("Unexpected Ollama request"))
    monkeypatch.setattr(generate.requests, "post", mock)
    return mock


def reply(post, text):
    post.side_effect = None
    post.return_value.json.return_value = {"response": text, "eval_count": 7, "load_duration": 1200000000}


def test_windows():
    text = " ".join(map(str, range(340)))
    chunks = chunk_pages({1: text, 2: "", 3: "last"})
    assert [c["page_num"] for c in chunks] == [1, 1, 1, 3]
    assert len(chunks[0]["text"].split()) == 180
    assert chunks[0]["text"].split()[-30:] == chunks[1]["text"].split()[:30]
    assert all(c["excerpt"] in text for c in chunks[:-1])


def test_sections():
    text = "Course Code\n:\nCS301\nCourse Title\n:\nAlgorithms\nUnit I\nsearch\nUnit II\nsort"
    chunks = chunk_pages({7: text}, "section")
    assert len(chunks) == 3
    assert "CS301" in chunks[0]["section_title"] and "Algorithms" in chunks[0]["section_title"]
    assert chunks[-1]["text"].startswith("[Page 7 | Section: Unit II]")
    assert all(c["excerpt"] in text for c in chunks)


def test_tokens():
    assert tokenize("The CS301 21BTAI401 L-T-P-C PCC-AI") == ["cs301", "21btai401", "l-t-p-c", "pcc-ai"]


@pytest.mark.parametrize("mode", ["fixed", "section"])
def test_real_pdf(mode):
    pages = extract_pages()
    assert len(pages) >= 40
    index = Index(load_chunks(mode))
    for page, phrase in [(17, "BS101 Physics-I"), (18, "PC208 Machine Learning"),
                         (25, "AU101 Sports and Yoga")]:
        assert phrase in " ".join(pages[page].split())
        hits = index.search(phrase)
        assert page in [h["page_num"] for h in hits]
        assert len(hits) <= 3
        assert all(h["excerpt"] in pages[h["page_num"]] for h in hits)


def test_no_request():
    index = Index(load_chunks("fixed"))
    for question in ("the and", "wimbledon", "BS101"):
        result = generate.answer(question, index, threshold=10000)
        assert result["abstain_reason"] == "low_retrieval_evidence"


@pytest.mark.parametrize("response,reason", [
    (" INSUFFICIENT_EVIDENCE\n", "model_abstained"),
    ("Unsupported [E4]", "invalid_citation"), ("Page 999 [E1]", "invalid_citation"),
    ("No source", "invalid_citation"), ("Supported [E2] [E1] [E2]", "")])
def test_generation(post, response, reason):
    reply(post, response)
    index = Mock()
    index.search.return_value = [dict(evidence_id=f"E{i}", page_num=i*7, score=5, excerpt="sample")
                                 for i in range(1, 4)]
    result = generate.answer("sample", index)
    assert result["raw_answer"] == response
    assert result["generated_tokens"] == 7
    assert result["abstain_reason"] == reason
    assert result["cited_pages"] == ([] if reason else [14, 7])
    if not reason:
        assert "[E2, p. 14]" in result["answer"]
    request = post.call_args.kwargs
    assert request["timeout"] == 120
    assert request["json"]["options"] == dict(num_thread=2, num_gpu=0, temperature=0,
                                              seed=42, num_predict=96, num_ctx=2048)


def test_smoke_and_report(tmp_path, post):
    from pathlib import Path
    reply(post, "Mock response [E1]")
    files = []
    for mode in ("fixed", "section"):
        out = tmp_path / f"{mode}.csv"
        run(Path("data/dev_smoke_queries.csv"), mode, out)
        files.append(out)
        with out.open() as f:
            rows = list(csv.DictReader(f))
        assert list(rows[0]) == FIELDS and len(rows) == 4
        assert all(not row["human_correct"] for row in rows)
        assert rows[-1]["abstain_reason"] == "low_retrieval_evidence"
        summary = json.loads((tmp_path / f"run_{mode}_summary.json").read_text())
        assert summary["total_peak_rss_mb"] >= summary["python_peak_rss_mb"] > 0
        assert summary["startup"]["load_sec"] == 1.2
        assert summary["startup"]["warmup_sec"] >= 0
        assert summary["mean_latency_sec"] == pytest.approx(sum(float(r["latency_sec"]) for r in rows) / 4)
    assert post.call_count == 8
    for i in (0, 4):
        warmup = post.call_args_list[i].kwargs
        assert warmup["timeout"] == 120
        assert warmup["json"]["options"] == dict(generate.OPTIONS, num_predict=1)
        assert warmup["json"]["model"] == generate.MODEL
    report = tmp_path / "report.md"
    compare(*files, report)
    assert "N/A" in report.read_text() and "100.0%" in report.read_text()


def test_app(monkeypatch, post):
    from streamlit.testing.v1 import AppTest
    get = Mock()
    get.return_value.json.return_value = {"models": [{"name": generate.MODEL}]}
    monkeypatch.setattr(generate.requests, "get", get)
    reply(post, "Five [E1].")
    ui = AppTest.from_file("src/app.py", default_timeout=60).run()
    assert not ui.exception
    ui.button[0].click().run()
    ui.button[-1].click().run()
    assert not ui.exception and len(ui.expander) == 3
    assert "[E1, p. 17]" in ui.text[0].value


def test_graded_comparison(tmp_path):
    from src.eval import timing
    files = []
    for mode in ("fixed", "section"):
        path = tmp_path / f"{mode}.csv"
        files.append(path)
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            for i, category in enumerate(["easy", "hard", "unanswerable"]):
                writer.writerow(dict(id=i, category=category, latency_sec=i+1,
                                     abstained=(i == 2), human_correct=int(i == 0 or mode == "section"),
                                     human_hallucinated=int(i == 1), human_citation_ok=int(i == 0)))
        summary = dict(csv=path.name, total_peak_rss_mb=234)
        (tmp_path / f"run_{mode}_summary.json").write_text(json.dumps(summary))
    out = tmp_path / "graded.md"
    compare(*files, out)
    report = out.read_text()
    assert "| Answerable accuracy | 50.0% | 100.0% |" in report
    assert "| Unsupported / all | 33.3% | 33.3% |" in report
    assert "| Citation page accuracy / answered | 50.0% | 50.0% |" in report
    assert timing([dict(latency_sec=i) for i in range(1, 21)])["p95_latency_sec"] == 19


def test_shared_citation_instructions(post):
    reply(post, "[E1] Sample text.")
    index = Mock()
    index.search.return_value = [dict(evidence_id="E1", page_num=12, score=5, excerpt="Sample text.")]
    for mode in ("fixed", "section"):
        result = generate.answer("sample", index, mode)
        assert result["answer"] == "[E1, p. 12] Sample text."
    first, second = post.call_args_list
    assert first == second
    prompt = first.kwargs["json"]["prompt"]
    assert "[E1]" in prompt.split("Question: sample")[-1]
    assert "[E2]" not in prompt and "[E3]" not in prompt
