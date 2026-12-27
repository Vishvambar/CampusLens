"""Read-only search diagnostics with no calls to Ollama."""
import argparse
import csv
import json
from pathlib import Path

from v3.extract import load_records
from v3.retrieve import Index
from v3.qa import answer

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="?")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    index = Index(load_records())
    with Path(__file__).with_name("smoke.csv").open() as f:
        queries = [args.question] if args.question else [r["question"] for r in csv.DictReader(f)]
    for q in queries:
        r = answer(q,index,retrieval_only=True)
        if args.json:
            print(json.dumps(dict(question=q,**r)))
        else:
            print(q,r["route"],r["answer"],r["reason"])
            for h in r["passages"]:
                print(h["id"],h["page"],round(h["score"],2),h["shown"][:120].replace("\n"," "))
