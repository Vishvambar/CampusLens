"""Development-only synthetic policies: no final assignment questions."""
from unittest.mock import patch
import pytest
from v3.qa import answer
from v3.retrieve import Index, semesters
from v3.test_qa import rec, course

def policy(page=2, value=50):
    return rec(page, f"The student has to obtain at least {value}% marks individually both in internal assessment and end semester exams to pass.")

@pytest.mark.parametrize("question,verdict", [
    ("Can I pass if I scored 17/40 in internals and 55/60 in the theory end sem?", "not met"),
    ("Can I pass if I scored 20/40 in internals and 30/60 in end semester?", "both components meet"),
    ("Can I pass with internal 19.999/40 and final exam 60/60?", "not met"),
])
def test_independent_threshold(question,verdict):
    with patch("v3.qa.call",side_effect=AssertionError("must not generate")):
        r=answer(question,Index([policy()]))
    assert not r["reason"] and verdict in r["answer"] and r["cited_pages"]==[2] and not r["llm_called"]

@pytest.mark.parametrize("question", [
    "Can I pass with 9/0 in internals and 30/60 in end semester?",
    "Can I pass with 41/40 in internals and 30/60 in end semester?",
    "Can I pass with 17/40 in internals? The end semester marks are not available.",
    "Can I pass with 17/40 in internals, 22/40 in internals and 30/60 in end semester?",
])
def test_invalid_or_incomplete_scores(question):
    with patch("v3.qa.call",side_effect=AssertionError("must not generate")):
        r=answer(question,Index([policy()]))
    assert r["abstained"] and not r["cited_pages"]

def test_conflicting_rule():
    r=answer("Can I pass with 20/40 in internals and 30/60 in end semester?",Index([policy(2,40),policy(3,60)]))
    assert r["abstained"] and not r["llm_called"]

def test_unrelated_weight_not_pass_threshold():
    r=answer("Can I pass with 20/40 in internals and 30/60 in end semester?",Index([rec(2,"The weight of internal assessment is 40% and the end semester exam is 60%.")]))
    assert r["abstained"] and not r["llm_called"]

def test_short_semester():
    assert semesters("Sem 3 and 4") == ["III","IV"]
    assert semesters("Sem. IV") == ["IV"]
    assert semesters("end sem") == []
    catalog=[course(2,"LX510","Optics",sem="II",credits="5"),course(3,"CS341","Optics",sem="V",credits="2")]
    r=answer("How many credits for Optics in Sem 5?",Index(catalog))
    assert "credits: 2" in r["answer"] and r["cited_pages"]==[3]

def test_degree_total_only_from_explicit_statement():
    evidence=rec(1,"The total number of credits proposed for the four-year degree is kept as 178.")
    row=course(2,"LX510","Optics",credits="4")
    r=answer("How many credits for the full four-year degree?",Index([row,evidence]))
    assert "178 credits" in r["answer"] and r["cited_pages"]==[1]

def test_explicit_module_focus_preserves_heading_and_citations():
    long = "Noise from the first module. "*20
    a=rec(11,long+"Module 2: Optical reflection. Mirrors and prisms. Module 3: unrelated material.",kind="prose",code="LX510",title="Optics")
    b=rec(12,"Unit 3: Laser diode physics. Module 4: echo.",kind="prose",code="LT505",title="Lasers")
    from v3.qa import passages,evidence_gap
    idx=Index([a,b])
    q, r=idx.search("Compare LX510 module 2 and LT505 unit 3.")
    assert len(q.module_requests)==2
    shown,prompt=passages(q,idx.passages(q,r))
    assert len(shown)==2 and "Module 2:" in shown[0]["shown"] and "Module 3:" not in shown[0]["shown"]
    assert "Unit 3:" in shown[1]["shown"] and "Module 4:" not in shown[1]["shown"]
    assert not evidence_gap(q,shown)

def test_missing_second_module_fails_closed():
    from v3.qa import passages,evidence_gap
    a=rec(11,"Module 2: Optical reflection.",kind="prose",code="LX510",title="Optics")
    idx=Index([a])
    q,r=idx.search("Compare module 2 and module 3 of LX510.")
    shown,prompt=passages(q,idx.passages(q,r))
    assert evidence_gap(q,shown)

def test_controlled_module_focus_switch():
    a=rec(11,"Module 1: unrelated introduction. Module 2: Optical reflection.",kind="prose",code="LX510",title="Optics")
    question="What topics are in module 2 of LX510?"
    q1,r1=Index([a],module_focus=False).search(question)
    q2,r2=Index([a],module_focus=True).search(question)
    assert q1.module_requests==[] and len(q2.module_requests)==1
    assert q1.targets==q2.targets==["LX510"]

def test_degree_statement_with_punctuation_and_distractors():
    records=[rec(1,"The total number of credits proposed for the four-year B. Tech/B.E. course is kept as 175."),
             rec(2,"Four year degree full total credits AI course " * 20)]
    r=answer("How many credits for the full four-year degree?",Index(records))
    assert "175 credits" in r["answer"] and r["cited_pages"]==[1]

def test_assessment_weights_require_explicit_heading():
    heading=rec(10,"F. Evaluation Scheme: a. For Theory Courses:")
    rule=rec(11,"(The weightage of Internal assessment is 35% and for End Semester Exam is 65%) The student has to obtain at least 50% marks individually both in internal assessment and end semester exams to pass. b. For Practical Courses: (The weightage of Internal assessment is 55% and for End Semester Exam is 45%) The student has to obtain at least 50% marks individually both in internal assessment and end semester exams to pass.")
    q="How much do internals and end semester count for theory vs practicals? What is the pass rule?"
    r=answer(q,Index([heading,rule]))
    assert "internal 35%" in r["answer"] and "internal 55%" in r["answer"] and "50%" in r["answer"] and r["cited_pages"]==[10,11]
    assert answer(q,Index([rule]))["abstained"]

def test_subordinate_when_is_not_timing_intent():
    from v3.retrieve import Query
    q=Query("What do we measure when the test runs?",{})
    assert "timing" not in q.attrs

def test_elective_options_join_slot_and_semester():
    a=course(4,"XXNNN","Professional Elective - V",sem="VIII",credits="3")
    b=course(5,"XXNNN","Professional Elective - VI",sem="VIII",credits="4")
    c=rec(10,"Note: This professional elective should be one out of Optical Networks / Quantum Geometry.",kind="detail",title="Professional Elective V",code="XXNNN",credits="3")
    d=rec(11,"Note: This professional elective should be one out of Robotics / Cloud Systems.",kind="detail",title="Professional Elective VI",code="XXNNN",credits="4")
    idx=Index([a,b,c,d])
    r=answer("In semester 8, which professional elective slots support Optical Networks and Robotics, and how many credits for both?",idx)
    assert "Combined credits: 7" in r["answer"] and set(r["cited_pages"])=={4,5,10,11}
    r=answer("In semester 8, which professional elective slots support Optical Networks and Quantum Geometry, and how many credits for both?",idx)
    assert "cannot both be counted" in r["answer"] and "Combined credits" not in r["answer"]

def test_prefer_requested_semester_table_for_same_field():
    a=course(4,"LX510","Optics",sem="VIII",credits="3")
    a["section"]="CORE COURSES"
    b=course(5,"LX510","Optics",sem="VIII",credits="3")
    b["section"]="SEMESTER VIII"
    r=answer("How many credits for LX510 in semester VIII table?",Index([a,b]))
    assert r["cited_pages"]==[5]

def test_module_title_literal_and_passage_focus():
    row=rec(2,"Course Code LX510 Optics. Module 1: Wave Interference- phenomena of superposition.",kind="prose",code="LX510",title="Optics")
    r=answer("What is the first module of LX510 called?",Index([row]))
    assert "Wave Interference" in r["answer"] and r["cited_pages"]==[2] and not r["llm_called"]
    from v3.qa import passages
    text="Course Code LX510 Optics. "+"Optics LX510 title and overview. "*30+"Platforms used in examples: QuasarSim and ParallaxLab. "
    rec2=rec(3,text,kind="prose",code="LX510",title="Optics")
    idx=Index([rec2])
    q,rank=idx.search("Which platforms are used as examples in Optics LX510?")
    shown,_=passages(q,idx.passages(q,rank))
    assert "QuasarSim and ParallaxLab" in shown[0]["shown"]

def test_exact_practical_and_two_type_extraction():
    a=rec(2,"List of Practicals: 1. Record the calibration and plot the residual curve. Measure the deviation at different settings. 2. Repeat.",kind="prose",code="LX510",title="Optics")
    b=rec(3,"Types of interference: constructive and destructive interference. Other notes.",kind="prose",code="LX510",title="Optics")
    idx=Index([a,b])
    r=answer("For the first practical in LX510, what do we record and measure?",idx)
    assert "Record the calibration" in r["answer"] and "Measure the deviation" in r["answer"] and r["cited_pages"]==[2]
    r=answer("What are the two types of interference we study in LX510?",idx)
    assert "constructive and destructive interference" in r["answer"] and r["cited_pages"]==[3]

def test_distinct_range_topic_required():
    a=rec(3,"Optics Research Committee meets in the laboratory. 3 to 6 faculty members are the members of the Optics Research Committee.")
    idx=Index([a])
    r=answer("How many faculty members are on the Optics Research Committee?",idx)
    assert "3 to 6 faculty members" in r["answer"] and r["cited_pages"]==[3]
