import csv
import sys
from pathlib import Path

import pymupdf
import requests
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.eval import monitor
from src.extract import PDF, load_chunks
from src.generate import MODEL, URL, answer
from src.retrieve import Index

st.set_page_config(page_title="CampusLens Local", page_icon="📚")
st.title("CampusLens Local")
with pymupdf.open(PDF) as pdf:
    st.caption(f"{PDF.name}  ·  {len(pdf)} PDF pages  ·  {MODEL}  ·  CPU only")
mode = st.radio("Chunking", ["fixed", "section"], index=1, horizontal=True)


@st.cache_resource
def get_index(mode, modified):
    return Index(load_chunks(mode))


@st.fragment(run_every=10)
def status():
    try:
        response = requests.get(URL + "/tags", timeout=2)
        response.raise_for_status()
        available = any(m["name"] == MODEL for m in response.json()["models"])
        st.badge("Local model ready" if available else "Model missing",
                 color="green" if available else "orange")
    except requests.RequestException:
        st.badge("Local Ollama unavailable", color="red")


status()
with open("data/dev_smoke_queries.csv", encoding="utf8") as f:
    samples = list(csv.DictReader(f))[:3]
for sample in samples:
    if st.button(sample["question"]):
        st.session_state.question = sample["question"]
question = st.text_input("Ask about your syllabus", key="question").strip()
if st.button("Find answer", type="primary", disabled=not question):
    try:
        index = get_index(mode, PDF.stat().st_mtime_ns)
        with st.spinner("Checking syllabus passages…"), monitor() as peaks:
            result = answer(question, index, mode)
    except requests.RequestException as error:
        st.error(f"Local inference failed. {error}")
        st.stop()
    with st.container(border=True):
        if result["abstained"]:
            st.warning("Abstained · Not found in approved syllabus")
            st.caption(result["abstain_reason"])
        else:
            st.subheader("Grounded answer")
            st.text(result["answer"])
            st.caption("Cited PDF pages · " + ", ".join(map(str, result["cited_pages"])))
    latency, score, ram = st.columns(3)
    latency.metric("Latency", f"{result['latency_sec']:.2f} s")
    score.metric("Top retrieval score", f"{result['top_bm25_score']:.2f}")
    ram.metric("Peak combined RSS", f"{peaks[2]:.0f} MiB")
    st.subheader("Source inspector")
    for h in result["passages"]:
        with st.expander(f"{h['evidence_id']} · Page {h['page_num']} · BM25 {h['raw_score']:.2f}"):
            st.caption(h["section_title"])
            st.text(h["excerpt"])
