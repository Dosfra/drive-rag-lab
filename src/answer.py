"""Turn retrieved chunks into a short, cited answer, or an honest "I don't know".

The model only sees chunks that already passed the permission filter. It must cite every
fact as [1], [2]... The list of sources (title, folder, date, Drive link) is built by code,
not by the model, so links can never be invented. An answer with no citation is treated as
a refusal and shown without sources.
"""

import re
import time

from src.company import language_name, profile, teams_text
from src.llm import generate
from src.parse import detect_language
from src.retrieve import retrieve

# {company}, {description} and {teams} come from the company profile (companies/<id>/company.yaml).
SYSTEM_PROMPT = """You are the internal document assistant of {company}, {description}.
You answer employees' questions using ONLY the numbered sources provided in the message.

Rules:
1. Use only facts stated in the sources. Never use outside knowledge and never guess.
2. Put the source number in square brackets after every factual sentence, for example [1] or [2][3].
3. If the sources do not contain the answer, say plainly that you cannot find this information in the documents the user can access, suggest which team might know (for example {teams}), and do not cite any source.
4. If two sources disagree, prefer the most recent version (higher version number or later date) and say so.
5. Never mention, guess or hint at documents or information that are not in the provided sources.
6. Answer in {language}, even when the sources are in another language.
7. Be short: 3 to 6 sentences, unless the user asks for detail. No preamble."""


def build_context(chunks: list[dict]) -> str:
    blocks = []
    for i, c in enumerate(chunks, start=1):
        blocks.append(f"[{i}] Document: {c['title']} (folder: {c['folder']})\n{c['text']}")
    return "\n\n---\n\n".join(blocks)


def cited_numbers(text: str, n_sources: int) -> list[int]:
    nums = {int(n) for n in re.findall(r"\[(\d+)\]", text)}
    return sorted(n for n in nums if 1 <= n <= n_sources)


def answer(conn, question: str, user_id: str, config: dict, chunks: list[dict] | None = None,
           feedback: str | None = None, rewritten: str | None = None, role: str = "main") -> dict:
    """Stage 8 options: `feedback` lists a reviewer's problems with a previous draft, to fix in this one;
    role="checker" writes with the larger model."""
    t0 = time.perf_counter()
    if chunks is None:
        chunks = retrieve(conn, question, user_id, config)
    language = language_name(detect_language(question))
    user_msg = f"Sources:\n\n{build_context(chunks)}\n\n=====\n\nQuestion: {question}"
    if feedback:
        user_msg += ("\n\n=====\n\nA reviewer rejected your previous answer for these reasons:\n" + feedback +
                     f"\nWrite a corrected answer in {language}. Follow all the rules, take numbers, days and dates "
                     "exactly from the sources (translated into the answer's language), cite every sentence, "
                     "and drop anything the sources do not state.")
    system = SYSTEM_PROMPT.format(company=profile()["name"], description=profile()["description"],
                                  teams=teams_text(), language=language)
    result = generate(system, user_msg, config, role=role)

    cited = cited_numbers(result.text, len(chunks))
    sources = []
    for n in cited:
        c = chunks[n - 1]
        sources.append({"n": n, "title": c["title"], "folder": c["folder"], "chunk_id": c["id"],
                        "date": c["modified_time"].date().isoformat(), "link": c["web_link"]})
    out = {
        "question": question, "user": user_id, "answer": result.text, "refused": not cited,
        "sources": sources, "chunks": chunks, "llm": result, "latency_ms": int((time.perf_counter() - t0) * 1000),
    }
    conn.execute(
        """insert into query_log (user_id, question, rewritten, retrieved_ids, reranked_ids, answer, latency_ms)
           values (%s, %s, %s, %s, %s, %s, %s)""",
        (user_id, question, rewritten, [c["id"] for c in chunks], [c["id"] for c in chunks], result.text,
         out["latency_ms"]),
    )
    return out


def format_answer(out: dict) -> str:
    """Answer text plus the numbered source list, as shown to the user."""
    lines = [out["answer"]]
    if out["sources"]:
        lines.append("\nSources:")
        for s in out["sources"]:
            lines.append(f"  [{s['n']}] {s['title']} ({s['folder']}, {s['date']}) {s['link']}")
    return "\n".join(lines)


def by_document(out: dict) -> tuple[str, list[dict]]:
    """For display: one source number per document instead of one per passage.
    "[1][2]" where passages 1 and 2 come from the same document becomes "[1]"."""
    docs, number_of = [], {}
    for s in out["sources"]:
        if s["title"] not in {d["title"] for d in docs}:
            docs.append({**s, "n": len(docs) + 1})
        number_of[s["n"]] = next(d["n"] for d in docs if d["title"] == s["title"])
    text = re.sub(r"\[(\d+)\]", lambda m: f"[{number_of[int(m.group(1))]}]" if int(m.group(1)) in number_of else "", out["answer"])
    for _ in range(3):  # "[1][1]" or "[1] [1]" -> "[1]"
        text = re.sub(r"\[(\d+)\]\s*\[\1\]", r"[\1]", text)
    return text, docs
