"""Keep PDF page numbers and original excerpt whitespace."""
import hashlib
import json
import re
from pathlib import Path

import pymupdf

PDF = Path("data/syllabus.pdf")
HEADING = re.compile(
    r"^(?:(?:\d{2})?[A-Z]{2,8}-?\d{3,5}[A-Z]?\b|PCC-\S+|"
    r"(?i:unit|module|semester)\s*[-:]?\s*(?:[IVX]+|\d+)\b|"
    r"(?i:course title|course code)\b|[A-Z ]+COURSES\b)"
)


def extract_pages(path=PDF):
    with pymupdf.open(path) as doc:
        return {page.number + 1: page.get_text() for page in doc}


def sections(text):
    title, start = "N/A", 0
    pattern = r"(?i:course code)\s*:\s*\S+\s+(?i:course title)\s*:\s*[^\n]+|[^\n]+"
    for line in re.finditer(pattern, text):
        heading = " ".join(line.group().split())
        if len(heading) <= 110 and HEADING.match(heading):
            yield title, text[start:line.start()]
            title, start = heading, line.start()
    yield title, text[start:]


def windows(text, mode):
    words = list(re.finditer(r"\S+", text))
    start = 0
    while start < len(words):
        end = min(start + 180, len(words))
        if mode == "section":
            while end > start + 1 and words[end-1].end() - words[start].start() > 1200:
                end -= 1
        yield text[words[start].start():words[end-1].end()]
        if end == len(words):
            break
        start = max(start + 1, end - 30)


def chunk_pages(pages, mode="fixed"):
    if mode not in ("fixed", "section"):
        raise ValueError(mode)
    chunks = []
    for page, text in pages.items():
        blocks = sections(text) if mode == "section" else [("N/A", text)]
        for title, block in blocks:
            for excerpt in windows(block, mode):
                prefix = f"[Page {page} | Section: {title}]\n" if mode == "section" else ""
                chunks.append(dict(chunk_id=len(chunks), page_num=page, section_title=title,
                                   text=prefix + excerpt, excerpt=excerpt))
    return chunks


def load_chunks(mode, path=PDF):
    cache = Path(f"outputs/chunks_{mode}.json")
    key = hashlib.sha256(path.read_bytes() + Path(__file__).read_bytes()).hexdigest()
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf8"))
        if data["key"] == key:
            return data["chunks"]
    chunks = chunk_pages(extract_pages(path), mode)
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps(dict(key=key, chunks=chunks)), encoding="utf8")
    return chunks
