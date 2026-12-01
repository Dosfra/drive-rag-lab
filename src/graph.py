"""Stage 8: a corrective loop around the RAG pipeline, built as a small LangGraph graph.

    rewrite -> retrieve -> grade --(nothing relevant, first try)--> reformulate -> retrieve (again)
                             |
                             v
                          generate -> check --(problem, first try)--> generate (again, with the problems listed)
                                        |                                  |
                                        v                                  v
                                       END                 still a problem: "I don't know" -> END

  - rewrite:     a follow-up like "et pour les produits frais ?" becomes a standalone question,
                 using the conversation. A first question is used as it is.
  - retrieve:    hybrid search + rerank, with the permission filter (src/retrieve.py).
  - grade:       the larger local model reads the 5 passages and says which help answer. If none
                 does, search again; the answer still sees all 5 passages (relevant ones first).
                 (The reranker's scores could not be used as the grade: they are not comparable
                 across languages. The 3B model was tried and copied the prompt's example or
                 rejected the right Dutch passage. See EVAL_RESULTS.md.)
  - reformulate: if no passage helps, the larger model rewords the question with the words a
                 company document would use, and we search once more.
  - generate:    the normal cited answer (src/answer.py).
  - check:       a larger local model checks every sentence against its cited sources
                 (numbers, days, dates must match). Code first checks that there are citations
                 and that no citation stands where a value should be ("ends on [1].").
                 If the check fails, the larger model writes the second answer, with the problems listed.
At most 2 retries in total: 1 extra search and 1 extra answer. Permissions are untouched:
every search still runs with the user's groups, so restricted text never enters the loop.
"""

import json
import re
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from src.answer import answer, build_context
from src.company import languages_text, profile, teams_text
from src.llm import generate
from src.parse import detect_language
from src.retrieve import retrieve_with_trace

MAX_SEARCHES = 2   # first search + 1 retry
MAX_ANSWERS = 2    # first answer + 1 retry

# A citation standing where a value should be: "se termine le [1].", "appeler au [1].", "porter : [1]".
# The small model sometimes does this; the larger checker does not always notice, so code checks it.
MISSING_VALUE = re.compile(
    r"(?:\b(?:le|la|les|au|aux|à|de|du|des|un|une|est|sont|par|the|a|an|at|to|of|is|are|by|het|een|op|van|bij"
    r"|der|die|das|am|um|el|los|las|en|il|lo|al|os|as|em|do|da)|:)\s*(?:\[\d+\]\s*)+[.!?]?\s*(?:$|\n)",
    re.I | re.M)

REFUSAL_WORDS = re.compile(r"ne trouve pas|pas d'information|aucune information|ne contien|cannot find|can't find|"
                           r"could not find|no information|kan .{0,20}niet vinden|geen informatie", re.I)

# {teams} comes from the company profile.
DONT_KNOW = {
    "fr": "Je ne peux pas confirmer cette information de façon fiable à partir des documents auxquels vous avez "
          "accès. Le service concerné ({teams}) pourra vous répondre.",
    "en": "I cannot reliably confirm this from the documents you have access to. The team in charge "
          "({teams}) should be able to answer.",
    "nl": "Ik kan dit niet betrouwbaar bevestigen op basis van de documenten waartoe u toegang hebt. "
          "De bevoegde dienst ({teams}) kan u verder helpen.",
    "de": "Ich kann diese Information anhand der Dokumente, auf die Sie Zugriff haben, nicht zuverlässig "
          "bestätigen. Die zuständige Abteilung ({teams}) kann Ihnen weiterhelfen.",
    "es": "No puedo confirmar esta información de forma fiable con los documentos a los que tiene acceso. "
          "El departamento responsable ({teams}) podrá responderle.",
    "it": "Non posso confermare questa informazione in modo affidabile con i documenti a cui ha accesso. "
          "Il servizio competente ({teams}) potrà risponderle.",
    "pt": "Não posso confirmar esta informação de forma fiável com os documentos a que tem acesso. "
          "O departamento responsável ({teams}) poderá responder.",
}


class State(TypedDict, total=False):
    question: str            # what the user typed
    history: list[dict]      # earlier turns: [{"role": "user"|"assistant", "text": ...}]
    user_id: str
    standalone: str          # question made self-contained (multi-turn)
    search_query: str        # what is sent to search (standalone, or reformulated)
    searches: int
    trace: dict              # every list from the last search (for the "How I found this" panel)
    chunks: list[dict]       # top 5 from the last search
    first_chunks: list[dict] # top 5 from the first search (the user's own wording)
    seen: list[str]          # every passage id any search returned (used by the permission test)
    relevant: list[dict]     # passages the grader kept
    answers: int
    feedback: str | None
    out: dict                # the answer (see src/answer.py)
    check: dict
    steps: list[str]         # human-readable log of what the loop did


# ------------------------------------------------------------------ prompts

REWRITE_SYSTEM = ("You rewrite follow-up questions for a document search engine. Reply with the rewritten "
                  "question only, in the same language as the last question, with no explanation.")
REWRITE_PROMPT = """Rewrite the last question of a conversation so that it can be understood on its own.

Example 1
Conversation:
user: Quel est le délai pour déclarer un litige ?
assistant: Le délai est de 48 heures [1].
Last question: Et pour un retour client ?
Standalone question: Quel est le délai pour déclarer un retour client ?

Example 2
Conversation:
user: Who do I call for an ALR-311 alert?
assistant: Call the refrigeration on-call team [1].
Last question: And at night?
Standalone question: Who do I call for an ALR-311 alert at night?

Now your turn
Conversation:
{history}
Last question: {question}
Standalone question:"""

REFORMULATE_SYSTEM = ("You help a search engine over internal company documents of {company}, "
                      "{description}. Reply with one search question only, no explanation.")
REFORMULATE_PROMPT = """The search found no useful passage for this question:
{question}

Write a short search query (at most 12 words) for the same question, using the formal words an official company document would use instead of everyday words (for example the formal noun for an everyday verb). Keep the meaning and the language of the question. Do not add new topics."""

GRADE_SYSTEM = "You check search results for a document assistant. Reply with JSON only."
GRADE_PROMPT = """Question: {question}

Search results:

{sources}

=====

For each search result, answer "yes" if it contains information that helps answer the question (even partly, even if written in another language), otherwise "no". Fill in this JSON:
{template}"""

CHECK_SYSTEM = ("You are a strict fact checker for a document assistant. You compare an answer with its "
                "numbered sources. Sources may be in {languages}. Reply with JSON only.")
CHECK_PROMPT = """Sources:

{sources}

=====

Question: {question}

Answer to check:
{answer}

=====

Check every sentence of the answer against the sources it cites:
- Numbers, days of the week, dates, codes and priorities must match the sources exactly. The answer may be in another language than the source: a correct translation counts as supported (for example "mardi" or "Tuesday" for "dinsdag"), a wrong one does not ("dinsdag" is Tuesday, not Sunday).
- A sentence that adds something the sources do not say is a problem.
- A sentence with a missing value (for example "ends on [1]." with no date) is a problem.
Reply with JSON: {{"problems": ["short description of each problem"]}}, or {{"problems": []}} if every sentence is supported."""


def _json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        return {}


def _sources(chunks: list[dict]) -> str:
    return build_context(chunks)


# ------------------------------------------------------------------ the graph

def build(conn, config: dict):
    """Compile the graph. `conn` (database) and `config` are shared by every node."""

    def rewrite(s: State) -> State:
        history = s.get("history") or []
        if not history:
            return {"standalone": s["question"], "search_query": s["question"], "searches": 0, "answers": 0,
                    "feedback": None, "steps": ["Question used as typed (first question of the conversation)."]}
        convo = "\n".join(f"{t['role']}: {t['text']}" for t in history[-4:])
        standalone = generate(REWRITE_SYSTEM, REWRITE_PROMPT.format(history=convo, question=s["question"]),
                              config, max_tokens=80).text.strip().splitlines()[0].strip().strip('"')
        standalone = standalone.removeprefix("Standalone question:").strip() or s["question"]
        return {"standalone": standalone, "search_query": standalone, "searches": 0, "answers": 0, "feedback": None,
                "steps": [f"Follow-up rewritten as a standalone question: \"{standalone}\""]}

    def retrieve(s: State) -> State:
        top_k = config["retrieval"]["top_k"]
        trace = retrieve_with_trace(conn, s["search_query"], s["user_id"], config, k=max(10, top_k))  # 10 kept for recall@10
        seen = s.get("seen", []) + [c["id"] for key in ("vector", "keyword", "final") for c in trace[key]]
        first = s.get("first_chunks") or trace["final"][:top_k]
        return {"trace": trace, "chunks": trace["final"][:top_k], "first_chunks": first,
                "searches": s["searches"] + 1, "seen": seen,
                "steps": s["steps"] + [f"Search {s['searches'] + 1}: \"{s['search_query']}\" "
                                       f"({len(trace['final'][:top_k])} passages)"]}

    def grade(s: State) -> State:
        # Speed-up: when the reranker is already very sure, skip the (slow) model grading. On the 40 test
        # questions every top score >= 0.8 was a correct document; wrong or unanswerable ones stayed below 0.53.
        sure = config["retrieval"].get("skip_grading_above")
        top = max((c.get("rerank_score") or 0) for c in s["chunks"]) if s["chunks"] else 0
        if sure is not None and top >= sure:
            relevant = [c for c in s["chunks"] if (c.get("rerank_score") or 0) >= sure]
            return {"relevant": relevant,
                    "steps": s["steps"] + [f"Grading skipped: the reranker is very sure (top score {top:.2f}); "
                                           f"{len(relevant)} of {len(s['chunks'])} passages above {sure}."]}
        template = "{" + ", ".join(f'"{n}": "yes or no"' for n in range(1, len(s["chunks"]) + 1)) + "}"
        reply = generate(GRADE_SYSTEM, GRADE_PROMPT.format(question=s["standalone"], sources=_sources(s["chunks"]),
                                                           template=template), config, max_tokens=60, json_mode=True,
                         role="checker").text
        verdicts = _json(reply)
        relevant = [c for n, c in enumerate(s["chunks"], start=1) if str(verdicts.get(str(n), "")).lower().startswith("y")]
        return {"relevant": relevant,
                "steps": s["steps"] + [f"Grading: {len(relevant)} of {len(s['chunks'])} passages judged relevant."]}

    def reformulate(s: State) -> State:
        system = REFORMULATE_SYSTEM.format(company=profile()["name"], description=profile()["description"])
        query = generate(system, REFORMULATE_PROMPT.format(question=s["standalone"]),
                         config, max_tokens=40, role="checker").text.strip().splitlines()[0].strip().strip('"')
        return {"search_query": query, "steps": s["steps"] + [f"Nothing relevant: search reworded as \"{query}\"."]}

    def write(s: State) -> State:
        # The grade decides whether to search again; it does not hide passages. The answer model sees all
        # 5 passages, those judged relevant first, so one grading mistake cannot hide the answer.
        # If no search found anything relevant, use the first search (the user's own words): the model's
        # rule is then to say it cannot find the answer.
        if s["relevant"]:
            chunks = s["relevant"] + [c for c in s["chunks"] if c not in s["relevant"]]
        else:
            chunks = s["first_chunks"]
        # A second draft (after a failed check) is written by the larger model: escalate only when needed.
        retry = bool(s.get("feedback"))
        out = answer(conn, s["standalone"], s["user_id"], config, chunks=chunks, feedback=s.get("feedback"),
                     rewritten=s["search_query"] if s["search_query"] != s["question"] else None,
                     role="checker" if retry else "main")
        n = s["answers"] + 1
        how = " by the larger model, with the checker's corrections" if retry else ""
        return {"out": out, "answers": n,
                "steps": s["steps"] + [f"Answer {n} written from {len(chunks)} passages{how}."]}

    def check(s: State) -> State:
        out, reply = s["out"], None
        if out["refused"]:  # no citation at all
            if REFUSAL_WORDS.search(out["answer"]):
                return {"check": {"ok": True, "problems": []},
                        "steps": s["steps"] + ["Check: the answer says the documents do not contain it (accepted)."]}
            problems = ["The answer has no source number: every sentence must end with [1], [2]..."]
        elif MISSING_VALUE.search(out["answer"]):
            gap = MISSING_VALUE.search(out["answer"]).group(0).strip()
            problems = [f'A value is missing: "{gap}" has a source number where the actual value (date, number, '
                        'phone number, list...) should be written.']
        else:
            chunks = out["chunks"]
            reply = generate(CHECK_SYSTEM.format(languages=languages_text()), CHECK_PROMPT.format(sources=_sources(chunks), question=s["standalone"],
                                                               answer=out["answer"]), config, max_tokens=300,
                             role="checker", json_mode=True).text
            parsed = _json(reply)
            if isinstance(parsed.get("problems"), list):
                problems = [str(p) for p in parsed["problems"] if str(p).strip()]
            else:  # unreadable verdict: never count it as a pass
                problems = ["Unreadable check result: " + reply.strip()[:300]]
        ok = not problems
        step = "Check: every sentence is supported." if ok else "Check found: " + " | ".join(problems)
        return {"check": {"ok": ok, "problems": problems, "raw": reply}, "feedback": None if ok else "- " + "\n- ".join(problems),
                "steps": s["steps"] + [step]}

    def dont_know(s: State) -> State:
        out = dict(s["out"])
        language = detect_language(s["standalone"])
        message = DONT_KNOW.get(language, DONT_KNOW["en"]).format(teams=teams_text())
        out.update(answer=message, refused=True, sources=[])
        return {"out": out, "steps": s["steps"] + ["Still not supported after a second answer: replied \"I don't know\"."]}

    def after_grade(s: State) -> str:
        if s["relevant"] or s["searches"] >= MAX_SEARCHES:
            return "write"
        return "reformulate"

    def after_check(s: State) -> str:
        if s["check"]["ok"]:
            return END
        return "write" if s["answers"] < MAX_ANSWERS else "dont_know"

    g = StateGraph(State)
    for name, fn in [("rewrite", rewrite), ("retrieve", retrieve), ("grade", grade), ("reformulate", reformulate),
                     ("write", write), ("check", check), ("dont_know", dont_know)]:
        g.add_node(name, fn)
    g.add_edge(START, "rewrite")
    g.add_edge("rewrite", "retrieve")
    g.add_edge("retrieve", "grade")
    g.add_conditional_edges("grade", after_grade, ["write", "reformulate"])
    g.add_edge("reformulate", "retrieve")
    g.add_edge("write", "check")
    g.add_conditional_edges("check", after_check, ["write", "dont_know", END])
    g.add_edge("dont_know", END)
    return g.compile()


def ask(conn, question: str, user_id: str, config: dict, history: list[dict] | None = None,
        on_step=None) -> dict:
    """Run the corrective loop once. Returns the answer dict plus the loop's steps and search trace.
    on_step(text), if given, is called with each new step as it happens (the UI shows them live)."""
    t0 = time.perf_counter()
    final, shown = {}, 0
    for state in build(conn, config).stream({"question": question, "user_id": user_id, "history": history or []},
                                            stream_mode="values"):
        final = state
        for step in state.get("steps", [])[shown:]:
            if on_step:
                on_step(step)
        shown = len(state.get("steps", []))
    out = dict(final["out"])
    out.update(question=question, steps=final["steps"], check=final["check"], trace=final["trace"], standalone=final["standalone"],
               search_query=final["search_query"], seen=final["seen"], searches=final["searches"],
               answers=final["answers"], latency_ms=int((time.perf_counter() - t0) * 1000))
    return out
