import argparse
import csv
import json
import math
import platform
import threading
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from statistics import mean

import psutil
import requests

from src.extract import load_chunks
from src.generate import MODEL, OPTIONS, TIMEOUT, URL, answer
from src.retrieve import Index

INPUT = "id category question reference_answer expected_pages".split()
FIELDS = INPUT + """model_answer abstained abstain_reason cited_pages top_bm25_score latency_sec
python_rss_mb ollama_rss_mb human_correct human_hallucinated human_citation_ok failure_note""".split()


def rss():
    processes = {}
    for proc in psutil.process_iter(["name"]):
        if (proc.info["name"] or "").lower().startswith("ollama"):
            processes[proc.pid] = proc
            try:
                for child in proc.children(recursive=True):
                    processes[child.pid] = child
            except psutil.NoSuchProcess:
                continue
    ollama = 0
    for proc in processes.values():
        try:
            ollama += proc.memory_info().rss
        except psutil.NoSuchProcess:
            continue
    return psutil.Process().memory_info().rss / 2**20, ollama / 2**20


@contextmanager
def monitor():
    peaks = [0, 0, 0]
    stop = threading.Event()

    def sample():
        python, ollama = rss()
        peaks[:] = map(max, peaks, (python, ollama, python + ollama))

    def loop():
        while not stop.wait(0.1):
            sample()

    sample()
    thread = threading.Thread(target=loop)
    thread.start()
    try:
        yield peaks
    finally:
        stop.set()
        thread.join()
        sample()


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def timing(rows):
    times = sorted(float(r["latency_sec"]) for r in rows)
    return dict(mean_latency_sec=mean(times), p95_latency_sec=times[math.ceil(.95 * len(times))-1])


def warmup():
    payload = dict(model=MODEL, prompt="Reply OK.", stream=False, keep_alive="15m",
                   options=dict(OPTIONS, num_predict=1))
    start = time.perf_counter()
    response = requests.post(URL + "/generate", json=payload, timeout=TIMEOUT)
    response.raise_for_status()
    elapsed = time.perf_counter() - start
    load = response.json()["load_duration"] / 1e9
    print(f"Warm-up {elapsed:.3f}s including model load {load:.3f}s", flush=True)
    return dict(warmup_sec=elapsed, load_sec=load)


def run(questions, chunk_mode, out):
    inputs = read(questions)
    if not inputs or list(inputs[0]) != INPUT:
        raise ValueError(f"Expected nonempty CSV with columns {INPUT}")
    counts = Counter({c: 0 for c in ("easy", "hard", "unanswerable")})
    if any(r["category"] not in counts for r in inputs):
        raise ValueError("Invalid category")
    rows = []
    if out.exists():
        raise FileExistsError(f"Preserving existing results at {out}")
    with monitor() as peaks:
        index = Index(load_chunks(chunk_mode))
        startup = warmup()
    for row in inputs:
        with monitor() as query_peaks:
            result = answer(row["question"], index, chunk_mode)
        peaks = list(map(max, peaks, query_peaks))
        if result["abstained"]:
            counts[row["category"]] += 1
        for field in ("abstained", "abstain_reason", "top_bm25_score", "latency_sec"):
            row[field] = result[field]
        row.update(model_answer=result["answer"], python_rss_mb=query_peaks[0],
                   ollama_rss_mb=query_peaks[1], cited_pages="|".join(map(str, result["cited_pages"])))
        rows.append(row)
        print(row["id"], row["model_answer"], row["abstain_reason"], flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    cpu = platform.processor() or platform.machine()
    if Path("/proc/cpuinfo").exists():
        cpu = next((s.split(":")[-1].strip() for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")), cpu)
    summary = dict(startup=startup, model=MODEL, options=OPTIONS, chunk_mode=chunk_mode, csv=out.name,
                   cpu=cpu, logical_cpus=psutil.cpu_count(), ram_gib=psutil.virtual_memory().total / 2**30,
                   python_peak_rss_mb=peaks[0], ollama_peak_rss_mb=peaks[1], total_peak_rss_mb=peaks[2],
                   abstentions=counts, **timing(rows))
    path = out.with_name(f"run_{chunk_mode}_summary.json")
    path.write_text(json.dumps(summary, indent=2), encoding="utf8")


def rate(rows, field):
    values = [r[field].strip().lower() for r in rows]
    if not values or "" in values:
        return "N/A"
    grades = {"1": 1, "true": 1, "0": 0, "false": 0}
    return f"{mean(grades[v] for v in values):.1%}"


def metrics(path, rows, mode):
    summary = json.loads(path.with_name(f"run_{mode}_summary.json").read_text(encoding="utf8"))
    if summary["csv"] != path.name:
        raise ValueError("Summary belongs to another run")
    easy = [r for r in rows if r["category"] == "easy"]
    hard = [r for r in rows if r["category"] == "hard"]
    unknown = [r for r in rows if r["category"] == "unanswerable"]
    answered = [r for r in rows if r["abstained"].lower() == "false"]
    return {"Easy accuracy": rate(easy, "human_correct"),
            "Hard accuracy": rate(hard, "human_correct"),
            "Answerable accuracy": rate(easy + hard, "human_correct"),
            "Unanswerable abstention": rate(unknown, "abstained"),
            "Unsupported / all": rate(rows, "human_hallucinated"),
            "Citation page accuracy / answered": rate(answered, "human_citation_ok"),
            "Mean latency (s)": f"{timing(rows)['mean_latency_sec']:.2f}",
            "p95 latency (s)": f"{timing(rows)['p95_latency_sec']:.2f}",
            "Peak combined RSS (MiB)": f"{summary['total_peak_rss_mb']:.1f}"}


def compare(before, after, out):
    left, right = read(before), read(after)
    if [[r[k] for k in INPUT] for r in left] != [[r[k] for k in INPUT] for r in right]:
        raise ValueError("Question sets or order differ")
    a, b = metrics(before, left, "fixed"), metrics(after, right, "section")
    lines = ["| Metric | Fixed | Section |", "|---|---:|---:|"]
    lines.extend(f"| {key} | {a[key]} | {b[key]} |" for key in a)
    report = "\n".join(lines) + "\n"
    out.write_text(report, encoding="utf8")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    for func, flags in [(run, ["questions"]), (compare, ["before", "after"])]:
        sub = commands.add_parser(func.__name__)
        sub.set_defaults(func=func)
        for flag in flags + ["out"]:
            sub.add_argument("--" + flag, type=Path, required=True)
        if func == run:
            sub.add_argument("--chunk-mode", choices=["fixed", "section"], required=True)
    args = vars(parser.parse_args())
    args.pop("func")(**args)
