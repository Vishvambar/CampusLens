"""Structured answers only when the requested operands and their units are explicit."""
import re
from decimal import Decimal

from v3.extract import HOURS, NUMBER, clean
from v3.retrieve import terms
from v3.policy import pass_decision, degree_total, assessment_weights, elective_slots, module_title, literal_curriculum_extract

MISSING = "missing_attribute_evidence"
INCOMPLETE = "incomplete_multi_source_evidence"
LABELS = {"weekly": "weekly hours", **{key:f"{key} hours" for key in HOURS}}


def numeric(value):
    # Footnotes, composite hours and ranges require interpretation.
    return Decimal(value) if re.fullmatch(NUMBER, value) else None


def fmt(value):
    return format(value.normalize(), "f")


def conflict(label, facts, cite):
    values = [numeric(v) for v in facts]
    difference = ""
    if len(values)==2 and None not in values:
        difference = f" Difference: {fmt(abs(values[0]-values[1]))} {label}."
    pairs = [f"{value} ({row['kind']}) {cite(row)}" for value,row in facts.items()]
    return f"The document disagrees on {label}: " + " versus ".join(pairs) + "." + difference


def conversion(rows, ranked, cite):
    rates = [r for r in ranked if r["kind"]=="rate"]
    parts, total = [], Decimal(0)
    if not rates:
        return None
    for key in HOURS:
        hours = {r["fields"][key]:r for r in reversed(rows) if key in r["fields"]}
        if len(hours)!=1:
            return None
        value, source = next(iter(hours.items()))
        count = numeric(value)
        if count is None:
            return None
        if not count:
            parts.append(f"0 {key} hours {cite(source)}")
            continue
        rules = {}
        for row in rates:
            f = row["fields"]
            if f["activity"] == key and Decimal(f["hours"])>0:
                rules[Decimal(f["credits"])/Decimal(f["hours"])] = row
        if len(rules)!=1:
            return None
        factor, rule = next(iter(rules.items()))
        total += count*factor
        parts.append(f"{key} {value} h {cite(source)} × {fmt(factor)} credits/h {cite(rule)}")
    return " + ".join(parts) + f" = {fmt(total)} credits."


def course_records(q, ranked, key):
    """Keep matching rows in retrieval order so citation numbers stay stable."""
    records = [r for r in ranked if r["key"] == key and r["kind"] in ("detail", "row")]
    if not q.sems:
        if re.search(r"\btable\b", q.q):
            records.sort(key=lambda r: 0 if r["kind"]=="row" else 1)
        return records

    scoped = []
    for record in records:
        semester = record["fields"].get("semester") or record.get("meta", {}).get("semester")
        if semester in q.sems:
            scoped.append(record)

    # An undated detail can contradict the semester table. Keep both for comparisons.
    if scoped and q.compare and re.search(r"\b(detail(?:ed)?|entry|agree|disagree)\b", q.q):
        for record in records:
            if record["kind"] != "detail" or record in scoped:
                continue
            if not record.get("meta", {}).get("semester"):
                scoped.append(record)
    if re.search(r"\btable\b",q.q):
        # If the user names a semester table, favor its explicitly labelled row
        # over a general category table with the same values. Retain conflicting details.
        scoped.sort(key=lambda r: 0 if r["kind"]=="row" and re.search(r"^semester\b",r["section"],re.I) else 1)
    return scoped


def resolve(q, ranked):
    """Return None for free text or (answer, cited rows, reason) for structured requests."""
    used = []
    def cite(row):
        if row not in used:
            used.append(row)
        return f"[E{used.index(row)+1}, p. {row['page']}]"

    def refuse(reason):
        return "", [], reason

    for policy in (pass_decision, degree_total, assessment_weights, elective_slots, module_title, literal_curriculum_extract):
        result = policy(q, ranked)
        if result is not None:
            return result
    if q.nav or not q.attrs:
        return None
    if re.search(r"\b(?:fee|stipend|version|deadline|salary|percentage|percent|attendance|marks?|cost|price|assessment)\b", q.q):
        return None
    if re.search(r"\belective slots?\b",q.q):
        # A single course detail is not proof of eligible slot(s) or combined credits.
        return None
    targets = q.targets
    attrs = list(q.attrs)
    groups = []
    if q.filter:
        if not q.sems or q.truncated_filter:
            return refuse(INCOMPLETE)
        field, value = q.filter
        selected = {}
        # Category labels come from the PDF, not a hand-written prefix map.
        classification = re.search(r"\b(core|audit|elective|science|humanities|engineering) courses?\b",q.q)
        for row in ranked:
            f = row["fields"]
            if row["kind"]!="row" or f.get("semester") not in q.sems or f.get(field)!=value:
                continue
            if classification and classification[1] not in terms(row["category_context"]):
                continue
            selected.setdefault((row["key"],f["semester"]),[]).append(row)
        groups = [(key,group) for (key,sem),group in selected.items()]
    elif q.total_sem:
        for sem in q.sems:
            group = [r for r in ranked if r["kind"]=="total" and r["fields"].get("semester")==sem]
            groups.append(("Semester "+sem,group))
    elif targets:
        # Avoid answering an ambiguous title by arbitrarily selecting the first code.
        if q.ambiguous and not q.sems:
            return refuse(MISSING)
        if q.compare and len(targets)==1 and re.search(r"\b(?:and|vs|versus|between|than)\b",q.q) and not re.search(
                r"\b(?:entry|detail|table|records?|agree|conflict)\b",q.q):
            return refuse(INCOMPLETE)
        for key in targets:
            group = course_records(q, ranked, key)
            if q.sems and q.ambiguous and not group:
                continue
            groups.append((key,group))
    else:
        return None

    if not groups or any(not g for _,g in groups):
        return refuse(INCOMPLETE if len(groups)>1 or q.compare else MISSING)
    if q.conversion:
        if len(groups)!=1:
            return refuse(INCOMPLETE)
        attrs = [a for a in attrs if a not in ("weekly",*HOURS)]
    results = []
    operands = {a:[] for a in attrs}
    for key, group in groups:
        f = group[0]["fields"]
        label = key if q.total_sem else clean(f.get("title","") + " " + f.get("code",""))
        clauses = []
        if q.conversion:
            formula = conversion(group,ranked,cite)
            if not formula:
                return refuse(INCOMPLETE)
            clauses.append(formula)
        if q.filter and classification:
            proof = next((r for r in ranked if r["key"]==key and r["section"]==group[0]["category_context"]),None)
            if not proof:
                return refuse(INCOMPLETE)
            clauses.append(proof["section"]+" "+cite(proof))
        if "category" in q.tokens or "classify" in q.tokens or "classification" in q.tokens:
            category = next((r for r in group if re.search(r"\[[A-Z]+\]", r["section"])),None)
            if not category:
                return refuse(INCOMPLETE)
            clauses.append(category["section"]+" "+cite(category))
        if re.search(r"\baudit courses?\b",q.q):
            audit_pages={r["page"] for r in group if r["kind"]=="row" and re.search(r"\baudit courses?\b",r["section"],re.I)}
            note=next((r for r in ranked if r["page"] in audit_pages and re.search(r"mandatory non-credit courses",r["text"],re.I)),None)
            if note:
                clauses.append("The audit table identifies these as mandatory non-credit courses "+cite(note))
        for attr in attrs:
            facts = {}
            for row in group:
                value = row["fields"].get(attr)
                if value:
                    if attr=="code" and not re.search(r"\d", value):
                        continue
                    facts.setdefault(value,row)
            if q.compare and len(groups)==1 and re.search(r"\b(?:agree|disagree|conflict|both records)\b",q.q):
                sources = [r for r in group if attr in r["fields"]]
                if len(sources)<2:
                    return refuse(INCOMPLETE)
                if len(facts)==1:
                    clauses.append("Matching records "+" ".join(cite(r) for r in sources))
            if not facts:
                return refuse(INCOMPLETE if len(groups)>1 or len(attrs)>1 else MISSING)
            unit = LABELS.get(attr,attr)
            if len(facts)>1:
                clauses.append(conflict(unit, facts, cite))
                continue
            value, source = next(iter(facts.items()))
            clauses.append(f"{unit}: {value} {cite(source)}")
            operands[attr].append((label,value))
        results.append(label+" — "+", ".join(clauses))

    if len(groups)>1 and (q.sum or q.compare):
        for attr, pairs in operands.items():
            if attr not in ("weekly","credits",*HOURS):
                continue
            numbers = [numeric(v) for _,v in pairs]
            if None in numbers or len(numbers)!=len(groups):
                return refuse(INCOMPLETE)
            label = LABELS.get(attr,attr)
            if q.sum and not (q.total_sem and q.compare) and not (q.filter and q.filter[0]==attr):
                results.append(f"Combined {label}: {fmt(sum(numbers))}.")
            if q.compare and len(pairs)==2:
                first, second = numbers
                if first == second:
                    results.append(f"Equal {label}.")
                else:
                    winner = pairs[0][0] if first > second else pairs[1][0]
                    difference = fmt(abs(first - second))
                    results.append(f"{winner} has {difference} more {label}.")
    return "\n".join(results), used, ""
