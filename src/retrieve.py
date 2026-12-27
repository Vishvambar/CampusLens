import re

from rank_bm25 import BM25Okapi

STOP = set("""a an and are at be by do does for from how i in is it many of on or
the their this to what when where which who why with can you tell me about""".split())


def tokenize(text):
    return [t for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower()) if t not in STOP]


class Index:
    def __init__(self, chunks):
        self.chunks = chunks
        self.tokens = [tokenize(c["text"]) for c in chunks]
        self.headings = []
        for c in chunks:
            titles = re.findall(r"(?i:course title)\s*:\s*([^\n]+)", c["excerpt"])
            titles += [s for s in c["excerpt"].splitlines() if s.isupper() and len(s.split()) >= 2]
            self.headings.append([set(tokenize(t)) for t in titles + [c["section_title"]]])
        self.bm25 = BM25Okapi(self.tokens)

    def search(self, question, k=3):
        terms = set(tokenize(question))
        codes = {t for t in terms if re.search(r"[a-z].*\d|\d.*[a-z]", t)}
        raw = self.bm25.get_scores(sorted(terms))
        hits = []
        for chunk, tokens, titles, score in zip(self.chunks, self.tokens, self.headings, raw):
            overlap = terms.intersection(tokens)
            if not overlap:
                continue
            heading = max(len(terms & t) + int(bool(t) and t <= terms) for t in titles)
            boost = sum(self.bm25.idf[t] for t in codes & overlap) + 1.5 * heading
            hits.append(dict(chunk, raw_score=float(score), score=float(score) + boost))
        hits.sort(key=lambda h: h["score"], reverse=True)
        for i, hit in enumerate(hits[:k], 1):
            hit.update(evidence_id=f"E{i}", normalized_score=hit["score"] / max(hits[0]["score"], 1e-9))
        return hits[:k]
