"""V4 · reliability development entry point, based on the frozen CampusLens Streamlit UI."""
import csv
import sys
from pathlib import Path

import pymupdf
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.eval import monitor
from src.generate import MODEL, URL
from v3.extract import PDF, load_records
from v3.qa import answer
from v3.retrieve import Index

st.set_page_config(page_title="CampusLens Local · V4", page_icon="📚")
st.title("CampusLens Local")
st.badge("V4 · reliability development",color="orange")
try:
    with pymupdf.open(PDF) as pdf:
        st.caption(f"{PDF.name} · {len(pdf)} physical pages · {MODEL} · CPU only")
except (OSError,ValueError,RuntimeError,pymupdf.FileDataError):
    st.error("Cannot open the local syllabus PDF. Check the file and try again.")
    st.stop()


@st.cache_resource
def get_index(modified):
    return Index(load_records())


@st.fragment(run_every=10)
def status():
    try:
        response=requests.get(URL+"/tags",timeout=2)
        response.raise_for_status()
        available=any(m["name"]==MODEL for m in response.json()["models"])
        st.badge("Local model ready" if available else "Model missing",
                 color="green" if available else "orange")
    except (requests.RequestException,ValueError,KeyError):
        st.badge("Ollama unavailable · table lookup still works", color="red")


status()
with (ROOT/"v3/smoke.csv").open(encoding="utf8") as file:
    samples=list(csv.DictReader(file))
for sample in samples[:3]:
    if st.button(sample["question"]):
        st.session_state.question=sample["question"]
question=st.text_input("Ask about your syllabus",key="question").strip()
if st.button("Find answer",type="primary",disabled=not question):
    try:
        with st.spinner("Checking the local syllabus…"), monitor() as peaks:
            index=get_index(PDF.stat().st_mtime_ns)
            result=answer(question,index)
    except (ValueError,OSError,RuntimeError,pymupdf.FileDataError) as exc:
        st.error(f"Syllabus processing failed. {exc}")
        st.stop()
    with st.container(border=True):
        if result["error"]:
            st.error("Local inference failed. Check Ollama and try again.")
        elif result["abstained"]:
            st.warning(result["answer"])
            st.caption(result["reason"])
            st.caption("The retrieved excerpts below are evidence for inspection, not a verified answer.")
        else:
            st.subheader("Answer")
            st.text(result["answer"])
            st.caption("Cited PDF pages · "+", ".join(map(str,result["cited_pages"])))
    latency,route,ram=st.columns(3)
    latency.metric("Query latency",f"{result['latency_sec']:.2f} s")
    route.metric("Route",result["route"])
    ram.metric("Peak combined RSS",f"{peaks[2]:.0f} MiB")
    st.subheader("Source inspector")
    for h in result["passages"]:
        cited=h in result["citations"]
        label="Cited" if cited else "Retrieved only"
        with st.expander(f"{label} · {h['evidence_id']} · PDF page {h['page']} · BM25 {h['raw_score']:.2f}"):
            st.caption(f"{h['section']} · printed page {h['printed'] or 'unknown'} · {h['id']}")
            if h["header"]:
                st.caption(f"Column headings from PDF page {h['header_page']}")
                st.text(h["header"])
            st.text(h["excerpt"])
