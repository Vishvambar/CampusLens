import csv
import json
from pathlib import Path
from unittest.mock import Mock

from v3 import run, qa
from v3.extract import load_records
from streamlit.testing.v1 import AppTest


def test_experimental_app(monkeypatch):
    get = Mock()
    get.return_value.json.return_value={"models":[{"name":qa.MODEL}]}
    monkeypatch.setattr(qa.requests,"get",get)
    post = Mock(side_effect=AssertionError("Unexpected HTTP request"))
    monkeypatch.setattr(qa.requests,"post",post)
    ui=AppTest.from_file("v3/app.py",default_timeout=90).run()
    assert not ui.exception
    ui.button[0].click().run()
    ui.button[-1].click().run()
    assert not ui.exception and ui.expander and ui.metric
    assert "tutorial hours: 0" in ui.text[0].value and "p." in ui.text[0].value
    ui.button[2].click().run()
    ui.button[-1].click().run()
    assert ui.warning[0].value==qa.NO_ANSWER and "Retrieved only" in ui.expander[0].label
    post.assert_not_called()


def test_checkpoint(monkeypatch,tmp_path):
    monkeypatch.setattr(run,"HERE",tmp_path)
    with (tmp_path/"smoke.csv").open("w") as f:
        f.write("id,question\\nS1,Credits for BS103?\\nS2,Credits for BS103?\\n".replace("\\n","\n"))
    get = Mock()
    get.return_value.json.return_value={"models":[{"name":qa.MODEL,"digest":"mock"}]}
    monkeypatch.setattr(run.requests,"get",get)
    monkeypatch.setattr(run,"warmup",lambda:{"warmup_sec":1})
    monkeypatch.setattr(run,"safe_to_continue",Mock(side_effect=[True,True,False]))
    import pytest
    with pytest.raises(SystemExit,match="Memory pressure"):
        run.run()
    out=next((tmp_path/"outputs").iterdir())
    data=json.loads((out/"run_v3_summary.json").read_text())
    assert not data["complete"] and data["rows"]==1 and data["llm_calls_avoided"]==1
    with (out/"run_v3.csv").open() as f:
        row=next(csv.DictReader(f))
        assert row["cited_pages"] and row["evidence"] and not row["human_correct"]
    assert json.loads((out/"evidence.jsonl").read_text())["citations"]


def test_actual_grid():
    rows=load_records()
    assert len({r["id"] for r in rows})==len(rows)
    assert any(r["kind"]=="row" and r["header_page"]!=r["page"] and
               r["fields"].get("semester") and r["section"] for r in rows)
    assert not any("AICTE Model Curriculum for UG Degree Course" in r["text"]
                   for r in rows if r["kind"]!="navigation")
