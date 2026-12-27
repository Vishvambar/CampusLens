"""Physical-page evidence. Grid geometry is used only inside detected tables."""
import json
import hashlib
import re
from collections import Counter
from pathlib import Path

import pymupdf

PDF = Path("data/syllabus.pdf")
SEM = re.compile(r"(?i)^semester\s*[-–:]?\s*([ivx]+|\d+)$")
DETAIL = re.compile(r"(?im)^\s*course code\s*:\s*([^\n]+)\s+course title\s*:\s*(.+?)\s+"
                    r"(?:number of )?credits?\s*:\s*([^\n]+)", re.S)
COLUMNS = {
    "code": "code", "coursecode": "code", "subjectcode": "code",
    "title": "title", "coursetitle": "title", "coursename": "title", "subject": "title",
    "category": "category", "semester": "semester", "sem": "semester",
    "weeklyhours": "weekly", "hoursperweek": "weekly", "weekly": "weekly",
    "c": "credits", "credit": "credits", "credits": "credits", "breakupofcredits": "credits",
    "l": "lecture", "t": "tutorial", "p": "practical",
    **{s + end: s for s in ("lecture", "tutorial", "practical") for end in ("", "hours")},
}
NUMBER = r"\d+(?:\.\d+)?"
HOURS = ("lecture", "tutorial", "practical")
RATE = re.compile(rf"(?i)({NUMBER})\s*(?:hrs?\.?|hours?)\s+(lecture|tutorial|practical)\b.*?({NUMBER})\s*credits?\b")


def clean(s):
    return " ".join((s or "").split())


def lines(page):
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block.get("lines", []):
            raw = "".join(span["text"] for span in line["spans"])
            if raw.strip():
                yield (line["bbox"][1] + line["bbox"][3]) / 2, raw


def heading(text):
    # The last heading before a grid is its closest section label.
    title = ""
    for line in text.splitlines():
        label = clean(line)
        category = re.search(r"\[[A-Z]{2,8}\]\s*$", line)
        if SEM.fullmatch(label) or category or (label.isupper() and len(label) >= 6):
            title = label
    return title


def table_rows(cells, context="", prior=None):
    """Return rows and a reusable schema only for unambiguous continuing grids."""
    cells = [[clean(s) for s in row] for row in cells]
    names = [COLUMNS.get(re.sub("[^a-z]", "", s.lower())) for s in cells[0]]
    known = [x for x in names if x]
    if ("title" in names or "category" in names) and "credits" in names and len(set(known)) == len(known):
        start = 1
    elif prior and len(cells[0]) == len(prior[0]) and not context:
        names, context = prior
        start = 0
    else:
        return [], None
    rows = []
    for idx in range(start, len(cells)):
        row = cells[idx]
        if len(row) != len(names):
            return [], None
        fields = {k: v for k, v in zip(names, row) if k and v not in ("", "-", "–", "—")}
        total = bool(re.match(r"(?i)^total\b", " ".join(row).strip()))
        if total:
            fields = {k: v for k, v in fields.items() if k in (*HOURS, "credits", "weekly")}
        elif not (fields.get("title") or fields.get("category")):
            rows.append((idx, "fallback", {}))
            continue
        elif "code" in names and not re.fullmatch(r"[\w(). /-]+", fields.get("code", "")):
            return [], None
        sem = SEM.fullmatch(context)
        if sem and "semester" not in names:
            fields["semester"] = sem[1].upper()
        for field in (*HOURS, "credits", "weekly"):
            value = fields.get(field)
            if value is None or (total and "+" in value):
                continue
            if not re.fullmatch(NUMBER + r"[\^*]?", value):
                # An unexpected number can indicate a shifted column. Keep the raw grid.
                return [], None
        if total:
            kind = "total"
        elif "title" in fields:
            kind = "row"
        else:
            kind = "category"
        rows.append((idx, kind, fields))
    if not rows or rows[0][1] == "fallback" and not start:
        return [], None
    schema = (names, context) if rows[-1][1] == "row" else None
    return rows, schema


def detail_fields(match, text):
    code, title, values = map(clean, match.groups())
    fields = dict(code=code, title=title)
    if value := re.match(NUMBER + r"\b", values):
        fields["credits"] = value[0]
    for label, value in re.findall(rf"\b([LTP])\s*:\s*({NUMBER})", values):
        fields[COLUMNS[label.lower()]] = value
    if category := re.search(r"(?i)course category\s*:\s*(\w+)", text):
        fields["category"] = category[1]
    if duration := re.search(r"(?i)\b\d+(?:\s*(?:to|[-–])\s*\d+)?\s*(?:weeks?|months?|days?)\b", text):
        fields["duration"] = duration[0]
    if timing := re.search(r"(?i)\b(?:\w+ )?break between semesters? [IVX\d]+ and [IVX\d]+\b", text):
        fields["timing"] = timing[0]
    return fields


def windows(raw, limit=870):
    """No overlap across headings. Inside prose, keep a short tail for sentence continuity."""
    while len(raw) > limit:
        end = max(raw.rfind("\n", limit//2, limit), raw.rfind(". ", limit//2, limit))
        if end < 0:
            end = raw.rfind(" ", limit//2, limit)
        end = end + 1 if end >= 0 else limit
        yield raw[:end]
        restart = raw.find(" ", end-90, end)
        raw = raw[restart + 1 if restart >= 0 else end:]
    if raw.strip():
        yield raw


def extract(path=PDF):
    records = []
    with pymupdf.open(path) as doc:
        if doc.needs_pass or not doc.is_pdf:
            raise ValueError("Expected a readable, unencrypted PDF")
        pages = [list(lines(page)) for page in doc]
        frequency = Counter()
        for page, page_lines in zip(doc, pages):
            # Count each label once per page, even when a margin repeats it.
            height = page.rect.height
            margin = set()
            for y, text in page_lines:
                if y < .07 * height or y > .92 * height:
                    margin.add(clean(text))
            frequency.update(margin)
        previous = None
        course = {}
        semester = ""
        for page, ls in zip(doc, pages):
            n = page.number + 1
            h = page.rect.height
            marginal = [(y,t) for y,t in ls if (y < .07*h or y > .92*h) and
                        (frequency[clean(t)] >= max(2, len(doc)//3) or clean(t).isdigit())]
            printed = next((clean(t) for y,t in marginal if clean(t).isdigit()), "")
            body = [(y,t) for y,t in ls if (y,t) not in marginal]
            raw = "\n".join(t for _,t in body)
            prior, previous = previous, None
            if not raw.strip():
                course = {}
                continue

            def add(kind, excerpt, fields=None, section="", header="", header_page=None, meta=None):
                fields = fields or {}
                labels = " | ".join(f"{k}: {v}" for k,v in fields.items())
                text = labels if kind in ("row","total","category") else clean(excerpt)
                records.append(dict(id=f"R{len(records)+1}", page=n, printed=printed, kind=kind,
                                    section=section, header=header, header_page=header_page,
                                    fields=fields, meta=meta or {}, excerpt=excerpt, text=text))

            drawings = len(page.get_drawings())
            cover = drawings < 5 and (len(clean(raw)) < 45 and clean(raw).isupper()
                                        or len(clean(raw)) < 320 and "www." in raw)
            if re.search(r"(?i)^(?:table of )?contents\b", raw.strip()) or cover or (
                    n == 1 and re.search(r"(?i)www\.|https?://",raw) and len(clean(raw)) < 500):
                add("navigation", raw)
                semester = ""
                course = {}
                continue

            covered = []
            # Detail forms have vertical keys. Keep them together with their prose.
            if not DETAIL.search(raw) and drawings >= 4:
                try:
                    tables = page.find_tables().tables
                except (RuntimeError, ValueError, IndexError):
                    tables = []
                bottom = 0
                for i, table in enumerate(tables):
                    _, top, _, end = table.bbox
                    above = "\n".join(t for y,t in body if bottom < y < top)
                    context = heading(above)
                    bottom = end
                    data = table.extract()
                    if not data:
                        continue
                    raw_table = page.get_text(clip=table.bbox)
                    if not raw_table.strip():
                        continue
                    rates = [RATE.fullmatch(clean(" ".join(v or "" for v in row))) for row in data]
                    if all(rates):
                        for j, m in enumerate(rates):
                            add("rate", page.get_text(clip=table.rows[j].bbox),
                                dict(hours=m[1], activity=m[2].lower(), credits=m[3]), context)
                    else:
                        carry = prior if i == 0 and top < .25*h and not above.strip() else None
                        parsed, schema = table_rows(data, context, carry and carry[0])
                        if not parsed:
                            if clean(raw_table):
                                add("fallback", raw_table, section=context)
                        else:
                            if parsed[0][0] == 0:
                                context, header, origin = carry[0][1], carry[1], carry[2]
                            else:
                                header, origin = page.get_text(clip=table.rows[0].bbox), n
                            for j, kind, fields in parsed:
                                excerpt = page.get_text(clip=table.rows[j].bbox)
                                if clean(excerpt):
                                    add(kind, excerpt, fields, context, header, origin)
                            if schema and i == len(tables)-1:
                                previous = schema, header, origin
                    covered.append((top,end))
            if covered:
                course = {}
            # Slice around grids instead of joining unrelated text across a table.
            bounds = [0] + [v for pair in covered for v in pair] + [h]
            for lo, hi in zip(bounds[::2], bounds[1::2]):
                part = "\n".join(t for y,t in body if lo < y < hi)
                for block in re.split(r"(?im)(?=^\s*course code\s*:\s*\S)|^\s*\*{4,}\s*$",part):
                    if not block.strip():
                        continue
                    match = DETAIL.match(block)
                    if not match:
                        for s in block.splitlines():
                            if m := SEM.fullmatch(clean(s)):
                                semester,course = m[1].upper(),{}
                    else:
                        course = {k:v for k,v in detail_fields(match, clean(block)).items() if k in ("code","title","category")}
                        if semester:
                            course["semester"] = semester
                    for j, piece in enumerate(windows(block)):
                        if not clean(piece):
                            continue
                        if match and j == 0:
                            add("detail",piece,detail_fields(match,clean(piece)),meta=course)
                        elif len(clean(piece).split()) >= 4:
                            add("prose",piece,meta=course)
    if not records:
        raise ValueError("No readable PDF text")
    return records


def load_records():
    """Cache only the bundled source. No caller-supplied output paths."""
    path = Path(__file__).parent / "outputs" / "index.json"
    key = hashlib.sha256(PDF.read_bytes()+Path(__file__).read_bytes()+pymupdf.VersionBind.encode()).hexdigest()
    if path.exists():
        data = json.loads(path.read_text(encoding="utf8"))
        if data["key"] == key:
            return data["records"]
    records = extract()
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"key":key,"records":records}),encoding="utf8")
    tmp.replace(path)
    return records
