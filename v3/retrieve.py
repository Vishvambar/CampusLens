"""BM25 and entity coverage. No question files, model calls or evaluation keys."""
import re
from collections import defaultdict

from rank_bm25 import BM25Okapi

from v3.extract import HOURS, SEM

ROMAN = "I II III IV V VI VII VIII IX X XI XII".split()
ORDINAL = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
CODE = re.compile(r"\b(?:\d{2})?(?:[A-Za-z]{2,8}-?|[A-Z]{2,8} )\d{3,5}[A-Za-z]?\b")
STOP = set("""a an the is are was be it its their do does did has have had at and or of in
on by for if about to from this that how many much what when why which who where list
tell me give please under each both these they as stated specified explain provide
can should would will with using use between per according syllabus document""".split())
SYN = {"lab":"practical","laboratory":"practical","lectures":"lecture","tutorials":"tutorial",
       "practicals":"practical","weekly":"week","weeks":"week","hrs":"hour","hrs.":"hour",
       "hours":"hour","credits":"credit","courses":"course",
       "semesters":"semester","internships":"internship","exam":"assessment","examination":"assessment",
       "weightage":"weight","marks":"mark","grade":"grade","grading":"grade","define":"definition",
       "meaning":"definition","means":"definition","mean":"definition","wrote":"author","written":"author"}


def norm(s):
    s = re.sub(r"(?i)\b(\w+)s (?=[ivx]+\b)", r"\1 ",s)
    return " ".join(re.findall(r"[a-z0-9]+",s.lower()))


def terms(s):
    return [SYN.get(w,w) for w in norm(s).split() if w not in STOP]


def code(s):
    return re.sub("[- ]", "", s.upper())


def semester(s):
    s = s.lower()
    if s in ORDINAL:
        return ROMAN[ORDINAL.index(s)]
    if s.isdigit() and 0 < int(s) <= len(ROMAN):
        return ROMAN[int(s)-1]
    return s.upper()


def semesters(q):
    found = []
    for m in re.finditer(r"(?i)\bsemesters?\s*[-:]?\s*([ivx]+|\d+)\b(?:\s*(?:and|versus|vs\.?|&|,)\s*([ivx]+|\d+)\b)?", q):
        found.extend(semester(g) for g in m.groups() if g)
    for m in re.finditer(r"(?i)\b(\d+|[a-z]+)(?:st|nd|rd|th)?\s+semester\b",q):
        if m[1].lower() in ORDINAL or m[1].isdigit() or m[1].upper() in ROMAN:
            found.append(semester(m[1]))
    return list(dict.fromkeys(found))


def identity(f):
    c = f.get("code","")
    return code(c) if CODE.fullmatch(c) else norm(f.get("title",""))


def attributes(q):
    attrs = []
    if re.search(r"\b(credits?|credit points?)\b", q):
        attrs.append("credits")
    if re.search(r"\b(hours?|hrs?|time per week|weekly load)\b",q):
        for field, label in zip(HOURS,("lecture|theory","tutorial","practical|lab(?:oratory)?")):
            if re.search(rf"\b({label})s?\b",q):
                attrs.append(field)
        if not set(attrs).intersection(HOURS):
            attrs.append("weekly")
    if re.search(r"\b(duration|how long|how many (?:days|weeks|months)|does .+ last)\b",q):
        attrs.append("duration")
    if re.search(r"\bwhen\b",q) and "semester" not in q and "deadline" not in q:
        attrs.append("timing")
    if re.search(r"\b(?:what|which) semester\b",q):
        attrs.append("semester")
    if re.search(r"\b(course code for|code of|what is the course code)\b", q):
        attrs.append("code")
    if re.search(r"\b(course title|course name|name of the course)\b",q):
        attrs.append("title")
    return attrs


class Query:
    def __init__(self, question, titles):
        self.question = question
        self.q = q = question.lower()
        self.tokens = set(terms(q))
        self.codes = list(dict.fromkeys(code(m) for m in CODE.findall(question)))
        self.sems = semesters(q)
        self.module = re.search(r"\b(module|unit)\s*[-:]?\s*(\d+|[ivx]+)\b",q)
        self.ordinal = re.search(r"\b("+"|".join(ORDINAL)+r") (module|unit)\b",q)
        self.attrs = attributes(q)
        self.nav = bool(re.search(r"\b(contents|index page|page range|cover page)\b",q))
        self.compare = bool(re.search(r"\b(compare|more|less|fewer|difference|differ|versus|vs|higher|lower|agree|conflict)\b",q))
        self.sum = bool(re.search(r"\b(together|sum|combined|total|altogether|add up)\b",q))
        self.conversion = "credits" in self.attrs and bool(re.search(
            r"\b(convert|conversion|equivalent|credit rules?|add up|calculate from)\b",q))
        self.targets = list(self.codes)
        self.ambiguous = False
        # Restrictive numeric predicates for row selection, independent of credit aggregation.
        values = "zero one two three four five six seven eight nine ten eleven twelve".split()
        numbers = {word:str(i) for i,word in enumerate(values)}
        match = re.search(r"\b(\d+(?:\.\d+)?|"+"|".join(values)+
                          r") (?:weekly )?(?:(lecture|tutorial|practical|lab) )?hours?\b",q)
        self.filter = None
        if match and re.search(r"\b(?:courses|subjects|modules|classes)\b",q):
            unit = "practical" if match[2]=="lab" else match[2] or "weekly"
            self.filter = (unit,numbers.get(match[1],match[1]))
        if not self.codes:
            # Longest titles first so e.g. a named advanced course is not its shorter namesake.
            text = " "+norm(q)+" "
            for title, keys in titles.items():
                if " "+title+" " not in text:
                    continue
                self.ambiguous |= len(keys)>1
                self.targets.extend(sorted(keys))
                text = text.replace(" "+title+" ", " ")
                suffix = re.search(r"\b([ivx]+)$",title)
                if suffix and (other := re.search(r"\b"+re.escape(title)+r" (?:and|vs) ([ivx]+)\b",norm(q))):
                    alt = title[:suffix.start()] + other[1]
                    self.targets.extend(titles.get(alt,[alt]))
            self.targets = list(dict.fromkeys(self.targets))
        self.total_sem = bool(self.sems and not self.targets and (self.sum or self.compare) and self.attrs
                              and not re.search(r"\bcourses?\b",q))
        self.split = [set(terms(x)) for x in re.split(r"(?i)\b(?:and|versus|vs)\b|[;?]",question)]
        self.split = [s for s in self.split if len(s)>=2]


def has_module(q, text):
    if not (q.module or q.ordinal):
        return True
    target=semester(q.module[2] if q.module else q.ordinal[1])
    return any(semester(m)==target for m in re.findall(r"(?i)\b(?:unit|module)\s*[-:]?\s*(\d+|[ivx]+)\b",text))


def overlaps_selected(hit, selected):
    """Deduplicate only within an entity. Different courses can have similar rows."""
    words = set(terms(hit["text"]))
    for previous in selected:
        if hit["key"] != previous["key"]:
            continue
        other = set(terms(previous["text"]))
        shorter = max(1, min(len(words), len(other)))
        if len(words & other) / shorter > .85:
            return True
    return False


class Index:
    def __init__(self, records):
        self.records = records
        titles = defaultdict(set)
        self.keys = []
        self.categories = {}
        for record in records:
            if record["kind"]=="row" and record["section"] and not SEM.fullmatch(record["section"]):
                self.categories[identity(record["fields"])] = record["section"]
        self.tokens = []
        for r in records:
            meta = r.get("meta",{})
            fields = r["fields"] or meta
            key = identity(fields)
            self.keys.append(key)
            title = norm(fields.get("title",""))
            if title and len(title)>3:
                titles[title].add(key)
            self.tokens.append(terms(" ".join([r["text"],r["section"],meta.get("code",""),
                                              meta.get("title",""),r["kind"]])))
        self.titles = dict(sorted(titles.items(),key=lambda t:-len(t[0])))
        self.bm25 = BM25Okapi(self.tokens)

    def search(self, question, limit=24):
        q = Query(question,self.titles)
        scores = self.bm25.get_scores(sorted(q.tokens))
        candidates = []
        for r, tokens, raw, key in zip(self.records, self.tokens, scores, self.keys):
            if (r["kind"]=="navigation") != q.nav:
                continue
            fields = r["fields"]
            sem = fields.get("semester") or r.get("meta",{}).get("semester","")
            target = key in q.targets
            overlap = set(tokens) & q.tokens
            if not target and not any(not t.isdigit() for t in overlap):
                continue
            modifiers = {}
            if target:
                modifiers["entity"] = 12
            elif q.targets and key:
                modifiers["different entity"] = -9
            if q.sems and sem:
                modifiers["semester"] = 7 if semester(sem) in q.sems else -12
            if q.filter and fields.get(q.filter[0]) == q.filter[1]:
                modifiers["numeric predicate"] = 10
            if q.total_sem and r["kind"]=="total" and sem:
                modifiers["semester total"] = 12
            if q.module or q.ordinal:
                if has_module(q,r["text"]):
                    modifiers["module heading"] = 12
            if q.tokens.intersection({"definition","conversion"}) and r["kind"]=="rate":
                modifiers["definition"] = 9
            if attr := set(fields) & set(q.attrs):
                modifiers["named "+",".join(sorted(attr))] = 4*len(attr)
            if r["kind"]=="detail" and target:
                modifiers["course detail"] = 3
            if r["kind"]=="row" and not q.attrs and not q.codes:
                modifiers["table without requested field"] = -4
            if r["kind"]=="prose" and len(tokens)<6 and (
                    r["text"].isupper() or r["text"].endswith(":")):
                modifiers["fragment"] = -5
            if r["kind"]=="rate" and not q.conversion and "definition" not in q.tokens:
                modifiers["not a course"] = -5
            if q.conversion and r["kind"]=="rate":
                modifiers["conversion rule"] = 10
            # Keep a signed raw score, including for small synthetic corpora with negative IDF.
            if overlap:
                modifiers["coverage"] = len(overlap)/max(1,len(q.tokens))
            final = float(raw) + sum(modifiers.values())
            candidates.append(dict(r, key=key, category_context=self.categories.get(key,""), raw_score=float(raw), score=final,
                                   why=modifiers, matched=sorted(overlap)))
        candidates.sort(key=lambda x:-x["score"])
        # Reserve a candidate for each side of an explicit comparison.
        reserved = []
        for target in q.targets:
            for record in candidates:
                if record["key"] == target:
                    reserved.append(record)
                    break
        if q.conversion:
            reserved.extend(r for r in candidates if r["kind"] == "rate")
        for sem in q.sems:
            for record in candidates:
                if record["fields"].get("semester") == sem:
                    reserved.append(record)
                    break

        # Reserve slots before applying the limit, then restore score order.
        unique = {r["id"]: r for r in reserved + candidates}
        ranked = list(unique.values())[:limit]
        ranked.sort(key=lambda row: -row["score"])

        # A partial set of matching courses would give a misleading total.
        q.truncated_filter = False
        if q.filter:
            field, value = q.filter
            for record in candidates:
                if record["fields"].get(field) == value and record not in ranked:
                    q.truncated_filter = True
                    break
        return q, ranked

    def passages(self,q,ranked,k=3):
        """Greedy diversity over query parts. Never use metadata as source text."""
        selected = []
        covered = set()
        remaining = list(ranked)
        groups = q.split if len(q.split) > 1 else []

        def coverage(record):
            matched = set(record["matched"])
            labels = set()
            for index, group in enumerate(groups):
                if len(group & matched) >= min(2, len(group)):
                    labels.add(index)
            if record["key"] in q.targets:
                labels.add(record["key"])
            return labels

        def priority(record):
            new_parts = coverage(record) - covered
            return record["score"] + 9 * len(new_parts)

        while remaining and len(selected) < k:
            hit = max(remaining, key=priority)
            remaining.remove(hit)
            if hit["score"]<=0 or (q.targets and hit["key"] not in q.targets and not q.nav):
                continue
            if q.nav:
                selected.append(hit)
                continue
            generic = {"course","credit","semester","definition","mapping","listed","week","hour","mark"}
            if not set(hit["matched"])-generic and hit["key"] not in q.targets and hit["kind"]!="rate":
                continue
            if hit["kind"]=="row" and not q.attrs and len(hit["matched"])<2 and selected:
                continue
            if not overlaps_selected(hit, selected):
                selected.append(hit)
                covered.update(coverage(hit))
        return selected
