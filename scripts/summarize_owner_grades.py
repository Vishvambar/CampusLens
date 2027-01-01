"""Summarize the applicant's own graded paired CSV. Never generate grades."""
import argparse
import csv
import collections
import json
import statistics
import math
from pathlib import Path

MODES=("heading_focus_off","heading_focus_on")
def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))
def grade(row,key):
    val=row[key].strip()
    if val not in ("0","1"):
        raise ValueError(f"{row['id']} {row['mode']} needs the applicant's 0/1 grade for {key}.")
    return int(val)
def evaluate(rows):
    if len(rows)!=50 or set(r["mode"] for r in rows)!=set(MODES):
        raise ValueError("Require 50 complete paired rows, 25 in each mode.")
    by={m:[r for r in rows if r["mode"]==m] for m in MODES}
    keys=("id","category","question","reference_answer","expected_pages")
    if [[r[k] for k in keys] for r in by[MODES[0]]]!=[[r[k] for k in keys] for r in by[MODES[1]]]:
        raise ValueError("Questions or references differ between modes.")
    result={}
    for mode, group in by.items():
        if collections.Counter(r["category"] for r in group)!={"easy":10,"hard":10,"unanswerable":5}:
            raise ValueError("Invalid category counts.")
        correctness=[grade(r,"human_correct") for r in group]
        hallucinated=[grade(r,"human_hallucinated") for r in group]
        answered=[r for r in group if r["abstained"].strip().lower()=="false" and not r["error"]]
        citation=[grade(r,"human_citation_ok") for r in answered]
        lat=sorted(float(r["latency_sec"]) for r in group)
        result[mode]=dict(accuracy=sum(correctness)/25,
            easy_accuracy=statistics.mean(grade(r,"human_correct") for r in group if r["category"]=="easy"),
            hard_accuracy=statistics.mean(grade(r,"human_correct") for r in group if r["category"]=="hard"),
            unknown_correctness=statistics.mean(grade(r,"human_correct") for r in group if r["category"]=="unanswerable"),
            unsupported_answers_count=sum(hallucinated),hallucination_rate=sum(hallucinated)/25,
            citation_accuracy_among_answered=statistics.mean(citation) if citation else None,
            false_refusals=sum(r["abstained"].lower()=="true" for r in group if r["category"]!="unanswerable"),
            mean_latency_s=statistics.mean(lat),p95_latency_s=lat[math.ceil(.95*len(lat))-1],
            peak_combined_rss_mib=max(float(r["combined_peak_rss_mib"]) for r in group),
            execution_errors=sum(bool(r["error"]) for r in group))
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("graded_csv",type=Path);p.add_argument("--out",type=Path);a=p.parse_args()
    result=evaluate(read(a.graded_csv));out=json.dumps(result,indent=2)
    if a.out:
        with a.out.open("x",encoding="utf8") as f:f.write(out+"\n")
    print(out)
