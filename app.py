"""Streamlit demo: ask the company's documents a question, as one of the demo users.

  uv run streamlit run app.py

Left: pick who is asking (their groups decide which Drive files they can read).
Middle: the chat, with numbered sources (title, folder, date, Drive link).
Under each answer: "How I found this", with the reworded question, the loop's steps, the passages
with their vector, keyword and rerank scores, and how many passages the permission filter removed
(a count only: nothing from a file the user cannot open is ever shown or sent to a model).
"""

import re

import pandas as pd
import streamlit as st
import yaml

from src import ROOT, store
from src.answer import answer, by_document
from src.company import profile
from src.llm import describe
from src.retrieve import removed_by_permissions, retrieve_with_trace, users

st.set_page_config(page_title="Drive RAG Lab", page_icon="📂", layout="wide")


@st.cache_resource
def connection():
    return store.connect()


@st.cache_resource
def settings() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text())


@st.cache_resource(show_spinner="Loading the search models (first visit only, about 20 seconds)...")
def warm_up() -> bool:
    """Load the embedding and reranker models once, when the page first opens, not on the first question."""
    from src.embed import embed_query
    from src.rerank import rerank
    embed_query("warm-up")
    rerank("warm-up", [{"title": "warm-up", "text": "warm-up"}], 1)
    return True


conn, config = connection(), settings()
warm_up()
company, people = profile(), users()
loop = config["toggles"].get("corrective_loop", False)

# --- Sidebar: who is asking -------------------------------------------------------------------
with st.sidebar:
    st.header(company["name"])
    st.caption(f"Document assistant demo ({company['description']}). Fictional company and data.")
    user = st.radio("Asking as", list(people), format_func=lambda u: people[u]["name"])
    st.write(f"**{people[user]['role']}**")
    st.write("Can read: " + ", ".join(g.removeprefix("group:") for g in people[user]["groups"]))
    fast = st.toggle("Fast answer (no correction loop)", value=False, disabled=not loop,
                     help="One search and one answer, without the relevance grading and the fact check: "
                          "about 3 times faster, slightly less accurate (25 instead of 29 correct out of 32 in tests).")
    if st.button("New conversation"):
        st.session_state.chat = []
    st.caption("Models: " + describe(config))
    st.caption("Search: " + ", ".join(k for k, v in config["toggles"].items() if v))

# Switching user starts a new conversation: earlier answers (and the history the loop rereads to
# understand follow-up questions) may contain things the new user is not allowed to see.
if st.session_state.get("user") != user:
    st.session_state.user = user
    st.session_state.chat = []
st.session_state.setdefault("chat", [])


# --- Display helpers --------------------------------------------------------------------------
def show_answer(out: dict) -> None:
    text, docs = by_document(out)
    st.markdown(text)
    if docs:
        st.markdown("**Sources**")
        for d in docs:
            title = d["title"].replace("_", "\\_")  # keep underscores visible in Markdown
            st.markdown(f"{d['n']}. [{title}]({d['link']}) ({d['folder']}, {d['date']})")


def preview(text: str, length: int = 160) -> str:
    """The start of a passage on one line, without Markdown symbols."""
    flat = re.sub(r"\s+", " ", re.sub(r"[#*|>`_]", " ", text)).strip()
    return flat[:length] + ("..." if len(flat) > length else "")


def score(value, digits=3) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def show_panel(out: dict) -> None:
    with st.expander("How I found this"):
        if out.get("standalone") and out["standalone"] != out["question"]:
            st.markdown(f"**Question understood as:** {out['standalone']}")
        if out.get("search_query") and out["search_query"] != out.get("standalone", out["question"]):
            st.markdown(f"**Search reworded as:** {out['search_query']}")
        if out.get("steps"):
            st.markdown("**Steps**")
            st.markdown("\n".join(f"{i}. {s}" for i, s in enumerate(out["steps"], start=1)))
        cited = {s["chunk_id"] for s in out["sources"]}
        rows = [{"#": i, "Document": c["title"], "Folder": c["folder"],
                 "Vector": score(c.get("vector_score")), "Keyword": score(c.get("keyword_score")),
                 "Rerank": score(c.get("rerank_score")), "Cited": "yes" if c["id"] in cited else "",
                 "Passage": preview(c["text"])}
                for i, c in enumerate(out["chunks"], start=1)]
        st.markdown("**Passages given to the answer model** (scores: higher is better; empty means "
                    "that search did not return the passage)")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        removed = out["removed"]
        st.markdown(f"**Permission filter:** {removed['passages']} passage(s) from {removed['files']} file(s) "
                    f"you cannot open were removed before the search results were ranked "
                    f"(count only, content never read).")
        st.caption(f"Time: {out['latency_ms'] / 1000:.0f} s")


def run(question: str, history: list[dict], on_step) -> dict:
    if loop and not fast:
        from src.graph import ask
        out = ask(conn, question, user, config, history=history, on_step=on_step)
        query = out["search_query"]
    else:
        trace = retrieve_with_trace(conn, question, user, config)
        on_step(f"Search: \"{question}\" ({len(trace['final'])} passages)")
        out = answer(conn, question, user, config, chunks=trace["final"])
        out["steps"] = [f"Search: \"{question}\" ({len(trace['final'])} passages)",
                        "Fast answer: written once, without relevance grading or fact check."]
        query = question
    out["removed"] = removed_by_permissions(conn, query, user)
    return out


# --- Chat -------------------------------------------------------------------------------------
st.title("Ask the documents")
st.caption("Answers come only from the Drive files you can open, with their sources. "
           "If the files do not contain the answer, the assistant says so.")

for turn in st.session_state.chat:
    with st.chat_message("user"):
        st.markdown(turn["question"])
    with st.chat_message("assistant"):
        show_answer(turn["out"])
        show_panel(turn["out"])

if question := st.chat_input("Your question, in any of the company's languages"):
    with st.chat_message("user"):
        st.markdown(question)
    history = []
    for turn in st.session_state.chat:
        history += [{"role": "user", "text": turn["question"]}, {"role": "assistant", "text": turn["out"]["answer"]}]
    with st.chat_message("assistant"):
        with st.status("Searching the documents...", expanded=True) as status:
            out = run(question, history, on_step=lambda step: st.write(step))
            status.update(label=f"Done in {out['latency_ms'] / 1000:.0f} s", state="complete", expanded=False)
        show_answer(out)
        show_panel(out)
    st.session_state.chat.append({"question": question, "out": out})
