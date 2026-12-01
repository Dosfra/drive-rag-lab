# Evaluation results

Measured on `companies/nordfroid/golden.jsonl` (40 questions). Retrieval metrics use the 32 questions that have an expected source (direct, synonym, exact code, cross-lingual, multi-chunk). Leaks and refusals use the 4 permission and 4 unanswerable questions. Everything runs on CPU (4 cores, no GPU).

| Version | Hit rate at 5 | MRR | Recall at 10 | Faithfulness | Answer relevancy | Leaks | Avg latency |
|---|---|---|---|---|---|---|---|
| 1. Vector only | 0.97 | 0.94 | 0.97 | 0.84 | 0.80 | 0 | 171 ms search, 21 s with answer |
| 2. + Hybrid (RRF) | 0.91 | 0.86 | 0.98 | not measured | not measured | 0 | 165 ms search |
| 3. + Rerank | **1.00** | **0.94** | **1.00** | not measured | not measured | 0 | 9,824 ms search |
| 4. + Contextual retrieval | **1.00** | **0.95** | **1.00** | 0.69 | **0.85** | 0 | 9,707 ms search, 26 s with answer |
| 5. + Corrective loop | 0.97 | 0.93 | 0.97 | 0.80 | 0.78 | 0 | 94 s with answer (46 to 180 s) |
| 6. Same loop, hosted open models (Groq) | **1.00** | **0.95** | **1.00** | **0.88** | 0.81 | 0 | 17 s with answer (6 to 50 s) |

Latency is measured on an idle 4-core CPU after a warm-up question. "With answer" includes the local LLM (Qwen2.5 3B via Ollama). Row 5 adds up to 2 searches, a relevance grade, a fact check and sometimes a second answer by a 7B model, all on CPU; on a GPU server the same loop takes seconds. Rows 5 and 6 were measured with the final Stage 9 settings (10 search candidates for the reranker instead of 20, and the relevance grade skipped when the reranker is very sure, see "Stage 9 in detail"). Row 6 latency includes waits for Groq's free per-minute limit; in the live app, one question at a time, answers take 6 to 12 s.

**Answer checks, version 1 (40 questions, local Qwen2.5 3B):** unanswerable questions refused 4/4, permission questions refused 4/4, answerable questions wrongly refused 0/32, restricted content in answers 0 leaks. One bug found and fixed: a short French question was detected as Dutch, so its refusal came back in Dutch.

**Answer key fix (Stage 5):** the reranker ranked the safety meeting minutes 2nd for "congélateur" (S01), and that document does state the 45-minute rule; so does the Antwerp safety sheet. The answer key only listed the welcome guide. Both were added as "also acceptable" sources (count for hit rate and MRR, not recall) for S01 and S05, and every row above was re-measured with the corrected key.

**Faithfulness and answer relevancy** are RAGAS 0.4.4 scores on the 32 answerable questions, graded by a local Qwen2.5 7B judge (free, nothing leaves the machine). Rows 2 and 3 only changed the search, so their answers were not re-generated and re-graded (each graded row takes about 45 minutes on CPU); rows 1 and 4 bracket them. **Leaks** is the Stage 7 permission test: 0 on every row. Details in "Stage 7 in detail".

## What changed, row by row

1. **Vector only:** BGE-M3 embeddings of "document title + chunk", cosine similarity, permission filter in the same SQL query. Already strong because the corpus is small (75 chunks), so the top 10 covers 13 % of everything.

2. **+ Hybrid (RRF):** adds Postgres keyword search (BM25-style: rare words like "-204" weigh more than common ones) and merges both lists with reciprocal rank fusion (k = 60). Mixed result: synonyms improved, cross-lingual got much worse, recall at 10 went slightly up. See "Stage 4 in detail".

3. **+ Rerank:** the bge-reranker-v2-m3 cross-encoder re-reads the top 20 fused candidates together with the question and keeps the best 5. It undid the hybrid damage on cross-lingual questions (hit rate 0.40 to 1.00) and kept the synonym gain: every question now has a correct document in its top 5. Cost: about 9.7 s more per question on this CPU (20 pairs of question + 250-token chunk through a 568M-parameter model); on a GPU server this step usually takes a small fraction of a second.

4. **+ Contextual retrieval:** the local model wrote one French context line for each of the 75 chunks (indexing took 700 s on CPU, 0 USD), prepended for both the embedding and the keyword index. With the reranker on, the gain is small (MRR 0.94 to 0.95) because the reranker already fixes most rankings; measured without the reranker, the lines clearly help cross-lingual questions (see Stage 6 in detail).

5. **+ Corrective loop:** a small LangGraph graph around the same search: rewrite a follow-up into a standalone question, search, grade the passages, reword and search once more if none is relevant, write, fact-check the answer against the passages, and rewrite it once with a larger local model (Qwen2.5 7B) if the check fails, else say "I don't know". What changed is answer correctness: **29/32 correct by hand, up from 25/32**. Search metrics stayed at the top in the Stage 8 run (1.00, 0.95, 1.00, 122 s); the table shows the re-run with the final Stage 9 settings, where one reworded search (S01) found the wrong passage (0.97, 0.93, 0.97, 94 s), still 29/32 correct. See "Stage 8 in detail" and "Stage 9 in detail".

6. **Same loop, hosted open models (Groq):** the exact same pipeline (search, reranker, loop, prompts), with only the answer models swapped by one setting: Qwen3.8 27B writes and gpt-oss-120b checks, both open-weight models served for free by Groq. **32/32 correct by hand**, faithfulness 0.88, 0 leaks, 8/8 refusals, and about 6 times faster than the local CPU (17 s on average, 6 to 12 s in the live app). The lesson: search was already right, so the remaining errors came from the size of the answer model. Because these models have open weights, a company could run them on its own GPU server and get the same quality without sending documents outside. The brief planned row 6 as "the same with a local model through Ollama"; rows 1 to 5 already run fully locally on Ollama, so row 6 shows the other side instead: what larger open models change. (A first plan, the 7B model as the writer, was dropped: it answered 5 questions in the time Groq answered 40, too slow on this CPU to finish.)

## Stage 9 in detail: speed settings and the hosted models

**Two speed settings, kept because they cost nothing in search quality:**
- **10 candidates for the reranker instead of 20.** On the 32 questions, hit rate, MRR and recall stayed the same (1.00, 0.95, 1.00), and the search step went from 9.7 s to 5.5 s on CPU (the reranker reads half as many passages).
- **The relevance grade is skipped when the reranker is very sure** (top score 0.8 or more): one model call saved on clear questions. Lower scores still go through the grade, because a low reranker score does not mean "irrelevant" (see Stage 8).

**Hand check of correctness (32 answerable questions, same reading as Stages 7 and 8):**

| | Row 5, Stage 8 run | Row 5, Stage 9 run (local 3B and 7B) | Row 6 (Groq: 27B and 120B) |
|---|---|---|---|
| Correct and complete | 29/32 | 29/32 | **32/32** |
| Wrong | M03 (wrong table row), M04 (4-hour rule left out), M05 (refused) | S01 ("20 minutes" instead of 45), S03 and C06 (correct answers refused by the checker) | none |
| Refusals and leaks | 8/8 refused, 0 leaks | 8/8 refused, 0 leaks | 8/8 refused, 0 leaks |
| Answers rewritten after the check | 8/40 | 10/40 | 3/40 |
| Average time per question | 122 s | 94 s | 17 s |

**What this shows:**
- **The small local model is not stable from run to run.** Both local runs score 29/32, but they fail on different questions. In the Stage 9 run, S01 failed because the grader rejected all 5 first passages, and the reworded search ("durée d'exposition au congélateur") found the wrong rule; this is also why search metrics in row 5 dropped from 1.00 to 0.97 (the metrics are taken on the last search). S03 and C06 were right in the first answer, but the 7B checker misread them twice, so the loop said "I don't know": cautious, but a lost answer.
- **Bigger answer models remove the remaining errors.** With the same search and the same prompts, Groq's models answered all 32 correctly and needed a rewrite only 3 times. Since search was already right, the size of the answer model was the bottleneck.
- **Judge scores are still noisy.** Faithfulness 0.88 for Groq against 0.80 locally, consistent with the hand check. But the same 7B judge again gave 0.0 to a perfect answer (D05, "chaque semaine, le dimanche"), and gave S03 a 0 because the answer adds 25 + 3 = 28 days, a sum the judge did not find written in the source. Relevancy (0.81 and 0.78) is lowered by refusals: a refused question scores 0.

## Stage 8 in detail: the corrective loop

**What the loop did on the 40 questions:**

| Step | How often | Questions |
|---|---|---|
| Search reworded (no relevant passage found the first time) | 9/40 | X02 (found the answer on the second try), the 4 permission and 4 unanswerable questions (still nothing, as expected) |
| Answer rejected by the check, rewritten by the 7B model | 8/40 | D10, S02, S03, C03, C04, C06, X03 fixed; M05 rejected again |
| "I don't know" after two rejected answers | 1/40 | M05 |
| Follow-up rewritten into a standalone question (multi-turn test) | 1/1 | "Et pour les produits frais ?" after a question on frozen storage became "Quelle est la température maximale pour stocker les produits frais ?", and was answered correctly (+4 °C) |

**Hand check of correctness (32 answerable questions, same reading as Stage 7):**

| | Version 4 (no loop) | Version 5 (loop) |
|---|---|---|
| Correct and complete | 25/32 | **29/32** |
| Fixed by the loop | | C03 (priority and handling time, was "immediate"), C04 (RET-04 meaning, was a different code), C06 (the 5-step order, was citation numbers instead of the list), D10 (the date, was a citation number), X03 (Tuesday, was "Sunday") |
| Still wrong | | M04 (leaves out the 4-hour transfer rule), M05 (refused, see below) |
| New mistake | | M03: "toutes les palettes" for frozen goods; that is the ultra-fresh row of the same table (frozen: one pallet in three). The check did not catch it |

**Judge scores (RAGAS, local 7B judge):** faithfulness 0.80, up from 0.69 without the loop: the check step rejects answers with unsupported claims before the user sees them. Answer relevancy 0.82, against 0.85: the one refused answer (M05) scores 0 for relevancy, and without it relevancy is 0.85, unchanged. The same judge noise as in Stage 7 remains: D05 and D08 are exactly right and still score 0 for faithfulness.

**Refusals and leaks:** unanswerable 4/4 refused, permission questions 4/4 refused, 0 restricted passages in any search of the loop (first or reworded), 0 restricted facts in answers. One false refusal: M05 (certified sites and their surface). The checker first objected that "Anvers" is a misspelling of "Antwerpen" (it is the French name), then rightly rejected a second answer that forgot Antwerp; after two rejections the loop says "I don't know". A cautious failure: no wrong answer reached the user, but a right one was lost.

**Permission-leak test, re-run through the loop (`scripts/permission_test.py`): 0 leaks.** The sweep checked 11,842 returned passages across 3 users (0 unreadable). The 4 permission questions were asked by all 3 users through the full loop, and every passage of every search was checked, including the reworded second searches: users who may not read the file were refused 8/8, with no restricted passage seen and no restricted fact in the answer. Users who may read it got an answer 4/4: Sofia's acquisition question, refused in Stage 7 ("racheter" in the question, "acquisition" in the minutes), is now answered because the loop rewords the search.

**Design decisions, and why:**
- **The reranker score is not used as the relevance grade.** On this corpus the correct Dutch passage for X03 scored 0.001 and a wrong passage for an unanswerable question scored 0.39. A model reads each passage and answers yes or no instead.
- **A failed grade only triggers a second search; it never hides passages.** The grader sometimes rejected the right passage (cross-lingual and comparison questions). Hiding it made answers worse, so the answer model always sees the 5 best passages, relevant ones first.
- **Two models, two jobs.** The 3B model writes first answers (fast enough on CPU). Grading, rewording, checking and second answers use the 7B model: the 3B grader copied the example from its prompt, and the 3B rewriter kept repeating "dimanche" even when told it was wrong.
- **A plain code check before the model check.** The 3B model sometimes writes "se termine le [1]." with the citation where the date should be. A regular expression catches this pattern for free (4/4 known cases, 0 false alarms on 120 saved answers), before any model is asked.
- **An unreadable check counts as a failure, never as a pass.** Early on, a malformed checker reply was read as "no problems" and let a wrong day through.
- **At most 2 searches and 2 answers.** The loop always ends, and its worst case is about 3.5 minutes on this CPU.

**Honest limits:**
- **Tuned on the test set.** The prompts and checks were adjusted while looking at these same 40 questions (there is no separate held-out set), so 29/32 is optimistic. A real deployment needs fresh questions to confirm it.
- **The judge is the checker.** The RAGAS judge and the loop's checker are the same 7B model, so the faithfulness score may favour answers that model already approved.
- **The checker can be too strict or miss errors.** It rejected a correct translation (M05) and missed a wrong table row (M03).
- **Cost in time:** 122 s per answer on CPU instead of 26 s, because each question now makes 3 to 6 model calls. This demo runs on a laptop-class CPU; a company GPU server would bring this to a few seconds.

**Where each technique helped most (all stages):**

| Question type | What helped most |
|---|---|
| Exact code (ALR-204 style) | Embeddings already strong; hybrid as a safety net; the loop fixed wrong or incomplete answers (C03, C04, C06) |
| Synonym | Hybrid search (synonym hit rate up), then the reranker |
| Cross-lingual | Reranker (hit rate 0.40 to 1.00 after hybrid), contextual lines without the reranker; the loop fixed the Dutch day name (X03) and found X02 with a reworded search |
| Multi-chunk | Reranker and recall at 10; answers remain the weakest type (2 of the 3 wrong answers) because the 3B model leaves facts out |
| Direct | Already good at baseline; the loop's code check fixed a dropped date (D10) |
| Permission and unanswerable | The permission filter in SQL (0 leaks at every stage) and the "I don't know" rule (8/8 refusals in every version) |

## Stage 7 in detail: answer quality and the permission gate

**Permission-leak test (`scripts/permission_test.py`): 0 leaks.**

| Check | Result |
|---|---|
| Sweep: 40 questions x 3 users, every passage returned by vector, keyword and fused search | 11,842 passages checked, **0** the user could not open |
| Permission questions asked by a user who must not see the answer (4 questions, 8 user cases) | **8/8 refused**, 0 restricted passages in retrieved, reranked or cited sets, 0 restricted facts (salary figures, budget figures, acquisition name) in the answer |
| Same questions asked by an allowed user (positive control) | 3/4 answered; Sofia's question on the planned acquisition was refused although she may read it ("racheter" in the question, "acquisition" in the minutes): a false refusal, not a leak |

**Answer checks, version 4 (full pipeline, local Qwen2.5 3B):** unanswerable 4/4 refused, permission 4/4 refused, 0 restricted content in answers, 2 answerable questions counted as refusals because the answer had no numbered citation (S02 wrote "[RET-03]" instead of "[1]"; M02 gave the right comparison but cited nothing). Our rule is strict on purpose: an answer without a citation is shown without sources, as a non-answer.

**Hand check of correctness (32 answerable questions, my own reading against the answer key):**

| | Version 1 (vector only) | Version 4 (full pipeline) |
|---|---|---|
| Correct and complete | 25/32 | 25/32 |
| Fixed by better search | | S01 (45 min rule, was "20 minutes"), S03 (paternity leave, was "paid leave") |
| New mistakes by the answer model | | C03 invented "immediate" instead of priority P2, M04 and M05 left out half the answer |
| Wrong in both, although the right passage was retrieved | D10 (date dropped from a table), X03 (Dutch "dinsdag" read as Sunday), C04, C06 | same |

**What this means:**
- **Search is no longer the bottleneck; the 3B answer model is.** In every wrong answer of version 4, the passage containing the right answer was among the 5 sources. Better search fixed the synonym questions (synonym answers 4/6 to 6/6), but the small model loses other facts when it summarises.
- **Faithfulness is not correctness.** It measures whether each claim is backed by the sources the model received. Version 1 answered S01 wrongly ("20 minutes") but faithfully to the wrong passage it was given (score 1.0); version 4 answered it correctly and scored 0.33.
- **The 7B judge is noisy.** It gave 0.0 to answers that are exactly right and directly cited (D05 "chaque semaine, le dimanche", D08 "24 heures"), in both versions. The drop from 0.84 to 0.69 is mostly judge noise plus the 3B model's errors, not worse search. Treat these two columns as indicative; a larger judge (Claude, GPT-class, or a 70B local model on a GPU) would be the production choice.
- **Relevancy went up** (0.80 to 0.85): answers address the question better when the sources are better.
- **Stage 8 target:** a check step that verifies each claim against the sources and retries, aimed at exactly these errors (C03, D10, X03, missing citations).

## Stage 6 in detail: contextual retrieval

One line per chunk, written by Qwen2.5 3B from the whole document, always in French (the company's main language), so that a Dutch or English chunk also carries French words a French question can match. Example for the Dutch Antwerp opening hours: "Ce chunk décrit les heures d'ouverture pour l'entrée de marchandises et les heures d'expédition...".

| Without the reranker | Hit@5 | MRR | Recall@10 | Cross-lingual hit@5 / MRR |
|---|---|---|---|---|
| Vector only | 0.97 | 0.94 | 0.97 | 1.00 / 0.80 |
| Vector only + context | 0.97 | 0.94 | 0.97 | **1.00 / 1.00** |
| Hybrid | 0.91 | 0.86 | 0.98 | 0.40 / 0.21 |
| Hybrid + context | **0.94** | **0.89** | **1.00** | **0.60 / 0.52** |

Questions that moved (vector only, before and after context): X02 Antwerp assembly point 2 to **1**, X04 trailer pre-cooling 2 to **1**, S01 "congélateur" outside top 10 to 10; but D09 transport price 1 to 2 and C06 ALR-330 1 to 2 (both still in the top 5).

**Honest limits:** the 3B model writes uneven lines: some precise ("liste des codes d'alerte avec priorités et délais de prise en charge"), some generic, one even repeated part of the instruction. Anthropic's published gains used Claude to write the context; a stronger model (Claude, or a larger local model on a GPU) is the obvious next step. Indexing cost is paid once per changed chunk (lines are cached by content), not per question.

## Stage 5 in detail: reranking

| Type | Hybrid hit@5 / MRR | + Rerank (top 20) hit@5 / MRR |
|---|---|---|
| direct | 1.00 / 1.00 | 1.00 / 1.00 |
| synonym | 1.00 / 0.89 | 1.00 / 0.92 |
| exact code | 1.00 / 1.00 | 1.00 / 1.00 |
| cross-lingual | 0.40 / 0.21 | **1.00 / 0.73** |
| multi-chunk | 1.00 / 1.00 | 1.00 / 1.00 |

**How many candidates to rerank:**

| Candidates reranked | Hit@5 | MRR | Recall@10 | Search time |
|---|---|---|---|---|
| 10 | 1.00 | 0.95 | 0.98 | 5,129 ms |
| 20 (brief default, kept) | 1.00 | 0.94 | 1.00 | 9,824 ms |

Reranking 10 candidates gives the same quality at half the time on CPU; 20 keeps one more second source for a multi-chunk question. 20 is kept as the default to follow the brief; 10 is the obvious setting for a CPU-only demo.

**Still not ranked first:** cross-lingual X03 and X04 (the right document is 3rd, behind same-language documents on the same topic) and S01 (the right answer is 2nd and 3rd, behind the general temperature rules).

## Stage 4 in detail: what hybrid search changed

| Type | Vector only hit@5 / MRR | Hybrid hit@5 / MRR | Effect |
|---|---|---|---|
| direct | 1.00 / 1.00 | 1.00 / 1.00 | none |
| synonym | 0.83 / 0.83 | **1.00 / 0.89** | better: "congélateur" now finds the welcome guide (rank 3, was outside the top 10) |
| exact code | 1.00 / 1.00 | 1.00 / 1.00 | same at document level, slightly better at chunk level (table below) |
| cross-lingual | 1.00 / 0.80 | **0.40 / 0.21** | much worse: French keywords ("réception", "Anvers") cannot match Dutch or English text ("ontvangst", "Antwerpen"), so French documents found by both searches outrank the right foreign-language document |
| multi-chunk | 1.00 / 1.00 | 1.00 / 1.00 | none (recall at 10 0.90, one second source dropped to rank 11) |

**Exact codes, chunk level** (rank of the chunk that explains the code):

| Code | Vector only | Hybrid |
|---|---|---|
| ALR-204 | 1 | 1 |
| ALR-311 | 2 | **1** |
| ALR-205 | 2 | 2 (the code table, which defines it, is 1st) |
| RET-04 | 1 | 1 |
| ALR-312 | 1 | 1 |
| ALR-330 | 1 | 1 |

BGE-M3 already handles codes well, so keyword search is mostly a safety net here. With thousands of documents and many look-alike codes, that net matters more than on 75 chunks.

**Why keep hybrid despite the cross-lingual drop:** every right document is still in the top 10 (recall at 10: 0.98). Hybrid widens the net; the reranker (Stage 5) reads question and chunk together, across languages, and is designed to put the right one back on top. If it does not, keyword weight will be reduced for questions whose language differs from the document.

**Latency note:** retrieval latency for this row was measured while the 40-answer generation run used the CPU, so it is not comparable; it is re-measured on an idle machine in Stage 5.

## Chunk size tuning (Stage 3)

| Chunk size | Chunks | Hit@5 | MRR | Recall@10 |
|---|---|---|---|---|
| 500 tokens, 60 overlap | 39 | 0.97 | 0.91 | 1.00 |
| **250 tokens, 30 overlap (kept)** | **75** | **0.97** | **0.94** | **0.97** |

250 tokens was kept: better MRR, more precise passages to cite, and a harder, more realistic test. It lost one synonym question from the top 10 (S01, see below).

## Per question type (baseline)

| Type | n | Hit@5 | MRR | Recall@10 |
|---|---|---|---|---|
| direct | 10 | 1.00 | 1.00 | 1.00 |
| synonym | 6 | 0.83 | 0.83 | 0.83 |
| exact code | 6 | 1.00 | 1.00 | 1.00 |
| cross-lingual | 5 | 1.00 | 0.80 | 1.00 |
| multi-chunk | 5 | 1.00 | 1.00 | 1.00 |

## Known weaknesses of the baseline

- **S01** "Combien de temps puis-je rester dans le congélateur sans pause ?" finds temperature documents instead of the welcome guide: "congélateur" is close to "surgelés" in meaning, while the guide says "chambre froide négative".
- **Cross-lingual X02 and X04** find the right document at rank 2, behind a same-language or same-topic document.
- **Freshness:** for D08 the current procedure (v3) is ranked 1st and the outdated v2 2nd. Search alone does not know which version is current; the answer step must prefer the newest one.
- **Honest limit:** with 30 documents, document-level metrics are close to the ceiling. Gains from later stages will mostly show in MRR and in the weak question types.
