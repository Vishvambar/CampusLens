"""Read-only reconstruction of the two frozen searches. Never regenerates their caches."""
import csv
import json
import math
import re
from pathlib import Path

from src.retrieve import Index

OUT = Path(__file__).parent / "outputs"


def replay():
    for name, mode in (("v1_fixed", "fixed"), ("v2_section", "section")):
        chunks = json.loads(Path(f"outputs/chunks_{mode}.json").read_text())["chunks"]
        index = Index(chunks)
        found = scores = citations = 0
        with open(f"outputs/run_{name}.csv", newline="") as src, (OUT / f"{mode}.jsonl").open("w") as dst:
            rows = list(csv.DictReader(src))
            for row in rows:
                hits = index.search(row["question"])
                top = hits[0]["score"] if hits else 0.
                scores += math.isclose(float(row["top_bm25_score"]), top, abs_tol=1e-9)
                expected = set(row["expected_pages"].split("|")) - {""}
                ranks = [i for i, h in enumerate(hits, 1) if str(h["page_num"]) in expected]
                found += bool(ranks)
                pairs = re.findall(r"\[(E\d+), p\. (\d+)\]", row["model_answer"])
                mapping = {h["evidence_id"]: str(h["page_num"]) for h in hits}
                ok = bool(pairs) and all(mapping.get(i) == p for i, p in pairs)
                citations += ok
                for rank, hit in enumerate(hits, 1):
                    hit["rank"] = rank
                    hit["cited"] = (hit["evidence_id"], str(hit["page_num"])) in pairs
                    assert chunks[hit["chunk_id"]]["excerpt"] == hit["excerpt"]
                print(json.dumps(dict(id=row["id"], expected_ranks=ranks, hits=hits,
                                      original_top=row["top_bm25_score"], cited_pairs_match=ok)), file=dst)
        print(mode, len(rows), "scores matched", scores, "expected page hits", found,
              "ID/page pairs consistent", citations)


if __name__ == "__main__":
    replay()
