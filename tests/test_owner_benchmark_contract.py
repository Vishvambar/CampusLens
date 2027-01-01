"""Synthetic file-validation checks; not an assignment question set."""
import csv
import pytest
from scripts.benchmark_local_pair import load_questions, summarize

def write_fixture(path, duplicate=False, bad_category=False):
    with path.open("w",newline="") as f:
        fields=["id","category","question","reference_answer","expected_pages"]
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for i in range(25):
            category="easy" if i<10 else "hard" if i<20 else "unanswerable"
            if bad_category and i==0:category="hard"
            writer.writerow(dict(id=f"fixture{i}",category=category,question="fixture-"+str(0 if duplicate and i==1 else i),reference_answer="fixture",expected_pages="1" if i<20 else ""))
    return path

def test_valid_contract(tmp_path):
    assert len(load_questions(write_fixture(tmp_path/"fixture.csv")))==25

@pytest.mark.parametrize("kwargs",[{"duplicate":True},{"bad_category":True}])
def test_reject_invalid_metadata(tmp_path,kwargs):
    with pytest.raises(ValueError):
        load_questions(write_fixture(tmp_path/"fixture.csv",**kwargs))

def test_ungraded_is_not_zero():
    out=summarize([])
    assert out["accuracy"] is None and out["hallucination_rate"] is None

def test_grade_summary_rejects_blank():
    from scripts.summarize_owner_grades import evaluate, MODES
    rows=[]
    for mode in MODES:
        for i in range(25):
            category="easy" if i<10 else "hard" if i<20 else "unanswerable"
            rows.append(dict(id=str(i),category=category,question=f"synthetic fixture {i}", reference_answer="fixture",expected_pages="1",mode=mode, human_correct="",human_hallucinated="",human_citation_ok="",abstained="false",error="",latency_sec="0.2",combined_peak_rss_mib="10"))
    with pytest.raises(ValueError):
        evaluate(rows)
    for x in rows:x.update(human_correct="1",human_hallucinated="0",human_citation_ok="1")
    assert evaluate(rows)[MODES[0]]["accuracy"]==1
