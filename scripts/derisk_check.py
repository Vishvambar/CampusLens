"""Run from the project root. Review the three table previews before proceeding."""
import platform
import re
import shutil
import sys
import time
from pathlib import Path

import psutil
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.eval import monitor
from src.extract import PDF
from src.generate import MODEL, OPTIONS, TIMEOUT, URL


def benchmark():
    tags = requests.get(URL + "/tags", timeout=5)
    tags.raise_for_status()
    model = next((m for m in tags.json()["models"] if m["name"] == MODEL), None)
    if not model:
        print("Missing model. Run ollama pull", MODEL)
        return False
    quant = model["details"]["quantization_level"]
    print(MODEL, quant)
    if quant != "Q4_K_M":
        return False
    payload = dict(model=MODEL, stream=False,
                   prompt="Explain how a library catalog works in about 75 words.",
                   options=OPTIONS)
    with monitor() as peaks:
        start = time.perf_counter()
        response = requests.post(URL + "/generate", json=payload, timeout=TIMEOUT)
        elapsed = time.perf_counter() - start
        response.raise_for_status()
        result = response.json()
    print("Peak RSS MiB (Python, Ollama, combined):", *map(round, peaks))
    count = result["eval_count"]
    speed = count * 1e9 / result["eval_duration"]
    print(f"{count} tokens, {speed:.2f} tok/s, {elapsed:.2f}s wall time")
    return elapsed <= 25 and count > 0 and peaks[1] > 0


def inspect_pdf():
    if not PDF.is_file():
        print("Missing", PDF)
        return False
    import pymupdf
    import pdfplumber

    with pymupdf.open(PDF) as doc:
        print("Pages:", len(doc))
        if len(doc) < 40:
            return False
        def table_score(page):
            text = page.get_text()
            headers = re.findall(r"credit|course code|L\W*T\W*P\W*C", text, re.I)
            return 10 * len(headers) + len(re.findall(r"\b\d\b", text))

        indices = sorted(range(len(doc)), key=lambda i: table_score(doc[i]), reverse=True)
        readable = True
        with pdfplumber.open(PDF) as other:
            for i in indices[:3]:
                primary = doc[i].get_text()
                alternate = other.pages[i].extract_text() or ""
                good = False
                for name, text in [("PyMuPDF", primary), ("pdfplumber", alternate)]:
                    flat = " ".join(text.split())
                    rows = re.findall(r"\b\d+(?:\.\d+)?(?: +\d+){2}\b", flat)
                    mixed = re.search(r"(?:[A-Z][a-z]){3}|[A-Z]\*+[A-Z]\*+[A-Z]", flat)
                    suspect = not rows or len(flat) < 80 or "�" in flat or bool(mixed)
                    print(f"Page {i+1} {name}, possible scrambled rows: {suspect}")
                    print(flat[:550])
                    good |= not suspect
                readable &= good
        return readable


if __name__ == "__main__":
    cpu = platform.processor()
    if Path("/proc/cpuinfo").exists():
        cpu = next((line.split(":")[-1].strip() for line in
                    Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")), cpu)
    print(platform.python_version(), cpu, f"{psutil.virtual_memory().total / 2**30:.2f} GiB")
    print("Ollama CLI:", shutil.which("ollama") or "missing")
    try:
        fast = benchmark()
    except requests.RequestException as error:
        print("Ollama unavailable:", error)
        fast = False
    readable = inspect_pdf()
    if not fast or not readable:
        raise SystemExit("STOP: Phase 0 incomplete or failed")
    print("Check table alignment manually before Phase 1.")
