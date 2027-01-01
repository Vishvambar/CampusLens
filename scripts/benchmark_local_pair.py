"""Run a single-factor, paired, human-authored evaluation on the owner's laptop.
The CSV must be independently authored and graded by the applicant.
Baseline = V4 without source-heading focus; candidate = same V4 with focus.
Never auto-grade the owner's evaluation. All generated outputs and metrics are saved.
"""
import argparse
import collections
import csv
import hashlib
import json
import math
import os
import platform
import statistics
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
import psutil
import requests
from src.eval import monitor, warmup
from src.generate import MODEL, OPTIONS, URL, TIMEOUT
from v3.extract import PDF, load_records
from v3.qa import answer
from v3.retrieve import Index

FIELDS=("id","category","question","reference_answer","expected_pages","mode","model_answer",
        "cited_pages","cited_ids","route","abstained","reason","error","raw_model_text",
        "llm_called","latency_sec","retrieval_sec","generation_sec","python_peak_rss_mib",
        "ollama_peak_rss_mib","combined_peak_rss_mib","human_correct","human_hallucinated","human_citation_ok","failure_note")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load_questions(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        items=list(csv.DictReader(f))
    required={"id","category","question","reference_answer","expected_pages"}
    if len(items)!=25 or not required.issubset(items[0] if items else {}):
        raise ValueError("Supply exactly 25 personally authored questions with required CSV columns.")
    count=collections.Counter(r["category"].strip().lower() for r in items)
    if count!={"easy":10,"hard":10,"unanswerable":5}:
        raise ValueError("Require exactly 10 easy, 10 hard, 5 unanswerable.")
    if len({r["id"].strip() for r in items})!=25 or len({r["question"].strip().casefold() for r in items})!=25:
        raise ValueError("IDs and questions must be unique.")
    for r in items:
        r["category"]=r["category"].strip().lower()
        if not all(r[k].strip() for k in ("id","question","reference_answer")):
            raise ValueError("No blank IDs, questions or reference answers.")
        if r["category"]!="unanswerable" and not r["expected_pages"].strip():
            raise ValueError("Answerable questions require reference PDF pages.")
    return items

def summarize(out):
    times=sorted(r["latency_sec"] for r in out)
    return {"n":len(out),"mean_latency_sec":statistics.mean(times) if times else None,
            "p95_latency_sec":times[math.ceil(.95*len(times))-1] if times else None,
            "peak_combined_rss_mib":max((r["combined_peak_rss_mib"] for r in out),default=None),
            "llm_calls":sum(r["llm_called"] for r in out),
            "abstentions":dict(collections.Counter(r["category"] for r in out if r["abstained"])),
            "execution_errors":sum(bool(r["error"]) for r in out),
            "accuracy":None,"hallucination_rate":None,"grading":"Independent human review required; blank values are not zero."}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("questions",type=Path,help="Applicant-authored frozen 25-question CSV.")
    p.add_argument("--out",type=Path,default=ROOT/"outputs"/f"paired_{time.strftime('%Y%m%d_%H%M%S')}")
    args=p.parse_args()
    questions=load_questions(args.questions.resolve())
    args.out.mkdir(parents=True,exist_ok=False)
    frozen_sha=sha(args.questions)
    tags=requests.get(URL+"/tags",timeout=5); tags.raise_for_status()
    model=next((m for m in tags.json()["models"] if m["name"]==MODEL),None)
    if model is None:
        raise RuntimeError("Download the local model before running offline.")
    start=time.perf_counter()
    recs=load_records()
    indexes={"heading_focus_off":Index(recs,module_focus=False),"heading_focus_on":Index(recs,module_focus=True)}
    warm=warmup()
    metadata=dict(scope="single-factor comparison; same V4 code and model; explicit module-heading focus toggled",
                  model=model,options=OPTIONS,ollama_version=requests.get(URL+"/version",timeout=5).json(),
                  question_sha256=frozen_sha,pdf_sha256=sha(PDF),
                  code_sha256={str(x.relative_to(ROOT)):sha(x) for x in sorted((ROOT/"v3").glob("*.py"))},
                  platform=platform.platform(),processor=platform.processor(),logical_cpus=psutil.cpu_count(),
                  ram_gib=psutil.virtual_memory().total/2**30,
                  cold_setup_and_warmup_sec=time.perf_counter()-start,warmup=warm,
                  pair_order="alternating; shared warm model; prompt cache effects possible",
                  candidate="heading_focus_on",complete=False)
    out=[]
    def checkpoint():
        metadata["metrics"]={mode:summarize([r for r in out if r["mode"]==mode]) for mode in indexes}
        t=args.out/"summary.tmp"
        t.write_text(json.dumps(metadata,indent=2,default=str));t.replace(args.out/"summary.json")
    checkpoint()
    try:
        with (args.out/"paired_evaluation.csv").open("x",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader()
            for n,row in enumerate(questions):
                for mode in (list(indexes) if n%2==0 else list(indexes)[::-1]):
                    with monitor() as mem:
                        r=answer(row["question"],indexes[mode])
                    result={k:row[k] for k in ("id","category","question","reference_answer","expected_pages")}
                    result.update(mode=mode,model_answer=r["answer"],cited_pages="|".join(map(str,r["cited_pages"])),
                                  cited_ids="|".join(h["id"] for h in r["citations"]),route=r["route"],abstained=r["abstained"],
                                  reason=r["reason"],error=r["error"],raw_model_text=r["raw"],llm_called=r["llm_called"],
                                  latency_sec=r["latency_sec"],retrieval_sec=r["retrieval_sec"],generation_sec=r["generation_sec"],
                                  python_peak_rss_mib=mem[0],ollama_peak_rss_mib=mem[1],combined_peak_rss_mib=mem[2],
                                  human_correct="",human_hallucinated="",human_citation_ok="",failure_note="")
                    writer.writerow(result);f.flush();out.append(result);checkpoint()
                    print(n+1,mode,r["route"],r["reason"],round(r["latency_sec"],2),flush=True)
                    if sum(bool(x["error"]) for x in out)>=3:
                        raise RuntimeError("Three inference errors; stopped with partial evidence.")
        metadata["complete"]=len(out)==50 and sha(args.questions)==frozen_sha
    finally:
        checkpoint()
    if not metadata["complete"]:
        raise SystemExit("Incomplete or question file changed; do not claim complete evaluation.")

if __name__=="__main__":
    main()
