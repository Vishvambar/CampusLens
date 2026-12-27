"""Local smoke or one-shot regression. Write only below the two V3 destinations."""
import argparse
import csv
import hashlib
import json
import math
import platform
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import mean

import psutil
import requests

from src.eval import monitor, warmup
from src.generate import MODEL, OPTIONS, TIMEOUT, URL
from v3.extract import PDF, load_records
from v3.qa import answer
from v3.retrieve import Index

HERE = Path(__file__).resolve().parent
RUN = HERE.parent/"outputs"/"v3_regression"
FIELDS = """id category question model_answer route abstained abstain_reason error cited_pages
cited_ids evidence latency_sec retrieval_sec generation_sec python_peak_rss_mib ollama_peak_rss_mib
combined_peak_rss_mib llm_called human_correct human_hallucinated human_citation_ok failure_note""".split()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def severe_pressure():
    path = Path("/proc/pressure/memory")
    if path.exists():
        full = next(s for s in path.read_text().splitlines() if s.startswith("full "))
        if float(full.split()[1].split("=")[1]) >= 10:
            return True
    return psutil.virtual_memory().available < 350*2**20


def safe_to_continue(meta):
    # Issue no requests during a stall. A persistent stall ends the run with a partial checkpoint.
    for _ in range(6):
        if not severe_pressure():
            return True
        print("Memory pressure: paused", flush=True)
        time.sleep(10)
        meta["pressure_wait_sec"] = meta.get("pressure_wait_sec",0) + 10
    return not severe_pressure()


def summarize(rows):
    metrics = {}
    for key in ["latency_sec","retrieval_sec","generation_sec"]:
        times = sorted(r[key] for r in rows)
        metrics["mean_"+key] = mean(times) if times else None
        metrics["p95_"+key] = times[math.ceil(.95*len(times))-1] if times else None
    return dict(rows=len(rows),errors=sum(bool(r["error"]) for r in rows),
                routes=dict(Counter(r["route"] for r in rows)),
                llm_calls=sum(r["llm_called"] for r in rows),
                llm_calls_avoided=sum(not r["llm_called"] and not r["error"] for r in rows),
                abstentions=dict(Counter(r["category"] for r in rows if r["abstained"])),
                reasons=dict(Counter(r["abstain_reason"] for r in rows if r["abstained"])),**metrics)


def result_row(source_row, result, sample):
    """Keep the CSV compact. The full candidate list goes into evidence.jsonl."""
    row = {key: source_row.get(key, "dev") for key in ("id", "category", "question")}
    for key in ("route", "abstained", "error", "latency_sec", "retrieval_sec", "generation_sec", "llm_called"):
        row[key] = result[key]

    evidence = []
    for passage in result["passages"]:
        evidence.append({key: passage[key] for key in ("id", "page", "evidence_id", "shown", "excerpt")})

    row["model_answer"] = result["answer"]
    row["abstain_reason"] = result["reason"]
    row["cited_pages"] = "|".join(map(str, result["cited_pages"]))
    row["cited_ids"] = "|".join(hit["evidence_id"] for hit in result["citations"])
    row["evidence"] = json.dumps(evidence, ensure_ascii=False)
    row["python_peak_rss_mib"], row["ollama_peak_rss_mib"], row["combined_peak_rss_mib"] = sample
    return row


def run(regression=False):
    source = HERE.parent/"data"/"eval_questions.csv" if regression else HERE/"smoke.csv"
    with source.open(encoding="utf-8-sig",newline="") as f:
        inputs = list(csv.DictReader(f))
    if regression and len(inputs)!=25:
        raise ValueError("Expected the frozen 25 rows")
    # Both destinations are exclusive. Never accept a user-supplied output file.
    out = RUN if regression else HERE/"outputs"/datetime.now().strftime("smoke-%Y%m%d-%H%M%S")
    out.mkdir(parents=True,exist_ok=False)
    print(out,flush=True)
    meta = dict(experiment="post-hoc regression" if regression else "developer smoke",
                complete=False,started=datetime.now().astimezone().isoformat(),
                model=MODEL,options=OPTIONS,timeout_sec=TIMEOUT,requested=len(inputs),
                sha256={p.name:sha(p) for p in [PDF,source,*sorted(HERE.glob("*.py"))]},
                machine=platform.platform(),logical_cpus=psutil.cpu_count(),
                ram_gib=psutil.virtual_memory().total/2**30)
    summary = out/"run_v3_summary.json"
    rows = []
    peaks = [0.,0.,0.]
    def checkpoint():
        meta.update(summarize(rows),python_peak_rss_mib=peaks[0],ollama_peak_rss_mib=peaks[1],
                    combined_peak_rss_mib=peaks[2])
        tmp = summary.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta,indent=2),encoding="utf8")
        tmp.replace(summary)

    checkpoint()
    try:
        if not safe_to_continue(meta):
            raise RuntimeError("Memory pressure before startup")
        with monitor() as peaks:
            start = time.perf_counter()
            index = Index(load_records())
            meta["index_sec"] = time.perf_counter()-start
            tags = requests.get(URL+"/tags",timeout=5)
            tags.raise_for_status()
            meta["digest"] = next(m["digest"] for m in tags.json()["models"] if m["name"]==MODEL)
            meta["startup"] = warmup()
        checkpoint()
        with (out/"run_v3.csv").open("x",encoding="utf8",newline="") as csvfile, (
                out/"evidence.jsonl").open("x",encoding="utf8") as evidence:
            writer = csv.DictWriter(csvfile,fieldnames=FIELDS)
            writer.writeheader()
            for source_row in inputs:
                if not safe_to_continue(meta):
                    meta["stopped"]="Memory pressure before next question"
                    break
                with monitor() as sample:
                    result = answer(source_row["question"],index)
                peaks = list(map(max,peaks,sample))
                row = result_row(source_row, result, sample)
                print(json.dumps(dict(id=row["id"],question=row["question"],**result),
                                 ensure_ascii=False),file=evidence,flush=True)
                writer.writerow(row)
                csvfile.flush()
                rows.append(row)
                checkpoint()
                print(len(rows),row["id"],row["route"],row["abstain_reason"],
                      round(row["latency_sec"],3),flush=True)
        meta["complete"] = len(rows)==len(inputs)
    except Exception as exc:
        meta["stopped"]=f"{type(exc).__name__}: {exc}"
        raise
    finally:
        meta["ended"]=datetime.now().astimezone().isoformat()
        checkpoint()
    if not meta["complete"]:
        raise SystemExit(meta["stopped"])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=["smoke","regression"])
    run(parser.parse_args().mode=="regression")
