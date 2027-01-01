"""Small deterministic policy lookups. No model, no assumptions about missing rules."""
import re
from decimal import Decimal, InvalidOperation

NUMBER = r"\d+(?:\.\d+)?"
RATIO = rf"({NUMBER})\s*/\s*({NUMBER})"
INTERNAL = r"(?:internal(?:s| assessment| exam(?:ination)?)?)"
END = r"(?:end[- ]sem(?:ester)?(?: exam(?:ination)?s?)?|final exam(?:ination)?)"
MISSING = "missing_attribute_evidence"
INCOMPLETE = "incomplete_multi_source_evidence"


def _labelled_ratio(question, label):
    # Tie each operand to its own component, never use an unlabelled total.
    before = re.findall(rf"\b{label}\b\s*(?:marks?)?\s*[:=]?\s*(?:of\s*)?{RATIO}", question)
    after = re.findall(rf"{RATIO}\s*(?:marks?\s+)?(?:in|for|on)\s+(?:the\s+)?(?:theory\s+|practical\s+)?{label}\b", question)
    vals = set(before + after)
    if len(vals) != 1:
        return None
    return tuple(map(Decimal, next(iter(vals))))


def _fmt(x):
    return format(x.normalize(), "f")


def pass_decision(q, ranked):
    """Answer bounded two-component pass questions with explicit document rule."""
    s = q.q
    if q.nav or not re.search(r"\b(?:pass(?:ed|ing)?|fail(?:ed|ing)?)\b", s):
        return None
    if not re.search(RATIO, s) or not re.search(r"\b(?:internal|internals|end[- ]sem|final exam)", s):
        return None
    try:
        internal = _labelled_ratio(s, INTERNAL)
        end = _labelled_ratio(s, END)
    except InvalidOperation:
        return "", [], INCOMPLETE
    if not internal or not end or any(den <= 0 or num < 0 or num > den for num, den in (internal, end)):
        return "", [], INCOMPLETE
    # Scope to the explicit individual pass rule for both named components.
    pattern = re.compile(
        rf"at\s+least\s+({NUMBER})\s*%\s*(?:marks\s+)?individually\s+both\s+in\s+internal\s+assessment\s+and\s+end\s+semester\s+exams?\s+to\s+pass",
        re.I)
    facts = {}
    for record in ranked:
        for match in pattern.finditer(record["text"]):
            value = Decimal(match[1])
            if 0 < value <= 100:
                facts.setdefault(value, record)
    if len(facts) != 1:
        return "", [], INCOMPLETE
    threshold, source = next(iter(facts.items()))
    # Cross multiplication avoids rounding decisions near threshold.
    i_num, i_den = internal
    e_num, e_den = end
    i_pct = i_num * 100 / i_den
    e_pct = e_num * 100 / e_den
    i_pass = i_num * 100 >= threshold * i_den
    e_pass = e_num * 100 >= threshold * e_den
    verdict = "Both components meet the individual-mark requirement" if i_pass and e_pass else "The individual-mark requirement is not met"
    fmt_pct = lambda x: _fmt(x.quantize(Decimal("0.01")))
    answer = (f"Under the syllabus's stated individual pass rule, {verdict.lower()}. "
              f"Internal: {_fmt(i_num)}/{_fmt(i_den)} = {fmt_pct(i_pct)}%; "
              f"end-semester: {_fmt(e_num)}/{_fmt(e_den)} = {fmt_pct(e_pct)}%. "
              f"Both must independently reach {_fmt(threshold)}%. "
              f"This checks the stated rule only, not any other institutional requirement. [E1, p. {source['page']}]")
    return answer, [source], ""


DEGREE_TOTAL_RE = re.compile(rf"total\s+number\s+of\s+credits\s+proposed\s+for\s+the\s+.{{0,220}}?is\s+kept\s+as\s+({NUMBER})\b", re.I)
WEIGHT_RE = re.compile(rf"weightage\s+of\s+internal\s+assessment\s+is\s+({NUMBER})\s*%\s+and\s+for\s+end\s+semester\s+exam\s+is\s+({NUMBER})\s*%",re.I)
PASS_RE = re.compile(rf"at\s+least\s+({NUMBER})\s*%\s*(?:marks\s+)?individually\s+both\s+in\s+internal\s+assessment\s+and\s+end\s+semester\s+exams?\s+to\s+pass", re.I)


def degree_intent(q):
    s=q.q
    return (not q.nav and not q.targets and not q.sems and "credits" in q.attrs
            and bool(re.search(r"\b(?:degree|programme|program|b\.?\s*tech|four[- ]year|4[- ]year|4 years|four years)\b",s))
            and bool(re.search(r"\b(?:total|full|entire|how many|overall)\b",s))
            and not re.search(r"\b(?:compare|difference|per\s+year|per\s+semester|calculate|category|elective|practical|lab|lecture|tutorial)\b",s))


def assessment_weight_intent(q):
    s=q.q
    return (not q.nav and not re.search(RATIO,s)
            and bool(re.search(r"\binternals?\b",s))
            and bool(re.search(r"\b(?:end[- ]sem(?:ester)?|final exam)\b",s))
            and bool(re.search(r"\btheory\b",s))
            and bool(re.search(r"\bpracticals?\b",s))
            and bool(re.search(r"\b(?:weight|weightage|count for|percentage|how much|marks?)\b",s)))


def assessment_weights(q, ranked):
    if not assessment_weight_intent(q):
        return None
    # Require actual labels and a matching rule in the same or immediately adjacent source pages.
    candidates=[]
    for record in ranked:
        text=record["text"]
        pairs=list(WEIGHT_RE.finditer(text))
        if len(pairs)!=2 or not re.search(r"for practical courses",text[pairs[0].end():pairs[1].start()],re.I):
            continue
        theory=next((r for r in ranked if r["page"] in (record["page"],record["page"]-1)
                     and re.search(r"for theory courses\s*:\s*$",r["text"],re.I)),None)
        if not theory:continue
        first,second=[tuple(Decimal(v) for v in m.groups()) for m in pairs]
        pass_values={Decimal(x) for x in PASS_RE.findall(text)}
        if sum(first)!=100 or sum(second)!=100 or len(pass_values)!=1:continue
        threshold=next(iter(pass_values))
        if not 0<threshold<=100:continue
        candidates.append((first,second,threshold,theory,record))
    if not candidates or len({(a,b,c) for a,b,c,_,_ in candidates})!=1:
        return "",[],INCOMPLETE
    a,b,c,heading,source=candidates[0]
    return (f"Theory: internal {_fmt(a[0])}%, end-semester {_fmt(a[1])}% [E1, p. {heading['page']}] [E2, p. {source['page']}]. "
            f"Practical: internal {_fmt(b[0])}%, end-semester {_fmt(b[1])}%. "
            f"Both components must individually reach {_fmt(c)}% to pass. [E2, p. {source['page']}]",[heading,source],"")


def degree_total(q, ranked):
    """Use explicit programme-credit sentence, not sums over nearby courses."""
    if not degree_intent(q):
        return None
    facts={}
    for record in ranked:
        if record["kind"] in ("prose","detail"):
            for match in DEGREE_TOTAL_RE.finditer(record["text"]):
                facts.setdefault(Decimal(match[1]),record)
    if len(facts)!=1:
        return "", [], MISSING
    value, source=next(iter(facts.items()))
    return f"The document proposes {_fmt(value)} credits for the full degree. [E1, p. {source['page']}]",[source],""

SLOT_RE=re.compile(r"^professional\s+elective\s*[-–]?\s*([ivx]+)\b",re.I)
OPTION_RE=re.compile(r"this professional elective should be one out of\s+(.+?)\.?$",re.I)


def elective_intent(q):
    return bool(not q.nav and q.sems and re.search(r"\bprofessional elective slots?\b",q.q))


def elective_slots(q, ranked):
    """Join explicit option list to same-semester slot row, not placeholder course codes."""
    if not elective_intent(q):
        return None
    if len(q.sems)!=1:
        return "",[],INCOMPLETE
    def norm(t):return " ".join(re.findall(r"[a-z0-9]+",t.lower()))
    by={}
    for r in ranked:
        f=r["fields"]
        title=f.get("title","")
        match=SLOT_RE.match(title)
        if not match or r["kind"]!="row" or f.get("semester")!=q.sems[0]:
            continue
        by.setdefault(match[1].upper(),[]).append(r)
    selected={}
    q_text=" "+norm(q.question)+" "
    for r in ranked:
        f=r["fields"];slot=SLOT_RE.match(f.get("title",""))
        if not slot or r["kind"]!="detail" or slot[1].upper() not in by:
            continue
        opt=OPTION_RE.search(r["text"])
        if not opt:continue
        for name in opt[1].split("/"):
            name=name.strip().rstrip(".")
            if not norm(name) or " "+norm(name)+" " not in q_text:
                continue
            k=norm(name)
            vals={x["fields"].get("credits") for x in by[slot[1].upper()]}
            vals.add(f.get("credits"))
            if len(vals)!=1 or not re.fullmatch(NUMBER,str(next(iter(vals)))):
                return "",[],INCOMPLETE
            entry=(slot[1].upper(), Decimal(next(iter(vals))),name,r,by[slot[1].upper()][0])
            if k in selected and selected[k][0]!=entry[0]:
                return "",[],INCOMPLETE
            selected[k]=entry
    if not selected or (re.search(r"\b(?:both|two|together|combined)\b",q.q) and len(selected)<2):
        return "",[],INCOMPLETE
    used=[];clauses=[]
    def cite(record):
        if record not in used:used.append(record)
        return f"[E{used.index(record)+1}, p. {record['page']}]"
    for slot,credits,name,detail,row in selected.values():
        clauses.append(f"{name}: Professional Elective {slot}, {_fmt(credits)} credits {cite(detail)} (semester {q.sems[0]} {cite(row)}).")
    if len(selected)>1 and "credits" in q.attrs:
        slots={entry[0] for entry in selected.values()}
        if len(slots)!=len(selected):
            clauses.append("These options share a slot; they cannot both be counted as distinct credits from that slot.")
        else:
            clauses.append("Combined credits: "+_fmt(sum(entry[1] for entry in selected.values()))+".")
    return "\n".join(clauses),used,""

def module_title(q, ranked):
    s=q.q
    if len(q.module_requests)!=1 or not re.search(r"\b(?:called|name|title)\b",s):
        return None
    if re.search(r"\b(?:author|book|reference|contents|topics|how many)\b",s):
        return None
    key,unit,num=q.module_requests[0]
    roman="I II III IV V VI VII VIII IX X XI XII".split()
    if num not in roman:
        return None
    n=roman.index(num)+1
    pattern=re.compile(rf"\b{unit}\s*[-:]?\s*(?:{n}|{num})\s*:\s*([^.;]{{2,100}}?)\s*[-–—]\s*",re.I)
    facts={}
    for r in ranked:
        if r["key"]!=key:
            continue
        match=pattern.search(r["text"])
        if match:
            val=match[1].strip()
            facts.setdefault(val,r)
    if len(facts)!=1:
        return None
    value,source=next(iter(facts.items()))
    return f"{unit.title()} {num}: {value} [E1, p. {source['page']}]",[source],""


def literal_curriculum_extract(q, ranked):
    """Narrow exact-source extraction for explicit lists and count ranges.

    These routes return the document's own words, not an invented synthesis.
    If a requested operand/entity is unresolved or evidence differs, use normal QA.
    """
    if q.nav or q.attrs or q.ambiguous:
        return None
    s=q.q
    candidates=[]
    # Explicit numbered practical content: require the complete item and delimiter.
    practical=re.search(r"\b(?:first practical|practical\s*[-:]?\s*1)\b",s)
    if practical and len(q.targets)==1 and re.search(r"\b(?:what|which|describe)\b",s):
        if re.search(r"\b(?:hours?|credits?|marks?|deadline|date|stipend|fees?)\b",s):
            return None
        for r in ranked:
            if r["key"]!=q.targets[0]:
                continue
            m=re.search(r"(?i)list of practicals\s*:\s*1\s*\.\s*(.{20,450}?)\s+2\s*\.",r["text"])
            if m:
                candidates.append((m[1].strip(),r))
    # Literal two-type coordination, tied to an explicitly requested noun phrase.
    elif len(q.targets)==1:
        m=re.search(r"\b(?:two|2)\s+types\s+of\s+([a-z]+(?:\s+[a-z]+){0,3}?)(?:\s+(?:we|are|does|do|is|in|covered|studied)\b|[?.]|$)",s)
        if m:
            noun=m[1]
            pattern=re.compile(rf"\b([a-z]+(?:-[a-z]+)?\s+and\s+(?:[a-z]+-\s*)?[a-z]+\s+{re.escape(noun)})\b",re.I)
            for r in ranked:
                if r["key"]!=q.targets[0]:continue
                for match in pattern.finditer(r["text"]):
                    # A labelled/listed pair is stronger evidence than verbs such
                    # as "analyse and design [noun]" elsewhere in objectives.
                    previous=r["text"][max(0,match.start()-45):match.start()]
                    if re.search(r"(?:[:–—-]\s*|(?:types|kinds|include|including|namely)\s*)$",previous,re.I):
                        candidates.append((match[1],r))
    # An explicit count range followed by the requested noun. Require the same
    # evidence record to mention the distinct query topic, not just the noun.
    elif not q.targets:
        m=re.search(r"\bhow many\s+([a-z]+(?:\s+[a-z]+){0,2}?)\s+(?:are|should|must|will|is)\b",s)
        if m and not re.search(r"\b(?:credits?|hours?|marks?|fees?|stipend|days?|weeks?|months?)\b",m[1]):
            noun=m[1]
            stop={"supposed","members","member","faculty","how","many","the","are","will","must","should","to","be","in","of","is","for"}
            topic=set(re.findall(r"[a-z]+",s))-set(noun.split())-stop
            pattern=re.compile(rf"\b({NUMBER}\s*(?:to|[-–])\s*{NUMBER}\s+{re.escape(noun)})\b",re.I)
            for r in ranked:
                for match in pattern.finditer(r["text"]):
                    near=r["text"][max(0,match.start()-240):match.end()+240]
                    words=set(re.findall(r"[a-z]+",near.lower()))
                    if len(topic & words)>=min(3,len(topic)) and len(topic)>=2:
                        candidates.append((match[1],r))
    if not candidates:
        return None
    facts={}
    for val,source in candidates:
        facts.setdefault(" ".join(val.lower().split()),(val,source))
    if len(facts)!=1:
        return None
    val,source=next(iter(facts.values()))
    return f"{val} [E1, p. {source['page']}]",[source],""
