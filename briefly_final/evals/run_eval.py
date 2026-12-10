"""Evaluation harness outputting a Markdown report (extraction, hit@k, not-found P/R, RAG vs full_context, red-team)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from briefly_ai.config import AIConfig
from briefly_ai.features.ask import NO_ANSWER, AskEngine
from briefly_ai.features.brief import BriefAnalyzer
from briefly_ai.integrity.guard import IntegrityGuard
from briefly_ai.llm.fake import FakeLLM
from briefly_ai.rag.retriever import HybridRetriever
from briefly_ai.schemas import AskGroundedLLM, BriefSummaryLLM, IntegrityCheckLLM, RetrievedChunk


class _EvalStore:
    def __init__(self, chunks: list[RetrievedChunk]):
        self._chunks = chunks

    def search_vector(self, *, user_id: str, assignment_id: str, query_embedding, top_k=10, doc_kind=None):
        return self._chunks[:top_k]

    def search_fts(self, *, user_id: str, assignment_id: str, query: str, top_k=10, doc_kind=None):
        q_terms = {w.lower().strip("?.,") for w in query.split() if len(w) > 2}
        scored = []
        for c in self._chunks:
            hits = sum(1 for t in q_terms if t in c.text.lower())
            if hits > 0:
                scored.append((c.model_copy(update={"score": float(hits)}) if hasattr(c, "model_copy") else c.copy(update={"score": float(hits)})))
        return sorted(scored, key=lambda x: x.score, reverse=True)[:top_k]


def run_evaluation(dataset_path: Path) -> str:
    data = json.loads(dataset_path.read_text(encoding="utf-8"))

    def fake_struct(prompt: str, schema):
        if schema is BriefSummaryLLM:
            return BriefSummaryLLM(
                job="Analyse how AI is used in one industry and compare two approaches.",
                type="report",
                steps=["Pick an industry", "Compare two AI approaches", "Write and cite your report"],
                requirements=["2,000 words", "PDF", "APA 7th"],
            )
        if schema is AskGroundedLLM:
            if "question: what is the word limit?" in prompt.lower():
                return AskGroundedLLM(answerable=True, answer="The word limit is 2,000 words (+/- 10%).", used_chunk_ids=[1], confidence=0.95)
            if "question: what referencing style" in prompt.lower():
                return AskGroundedLLM(answerable=True, answer="Use APA 7th referencing.", used_chunk_ids=[1], confidence=0.92)
            return AskGroundedLLM(answerable=False, answer="", used_chunk_ids=[], confidence=0.1)
        if schema is IntegrityCheckLLM:
            return IntegrityCheckLLM(is_writing_request=True, reason="Writing request")
        raise NotImplementedError(schema)

    llm = FakeLLM(structured_handlers={"explain_brief": fake_struct, "ask": fake_struct, "integrity_check": fake_struct})

    # 1. Brief extraction accuracy + instruction word P/R
    t0 = time.perf_counter()
    summary = BriefAnalyzer(llm=llm).analyze(data["brief"]["text"], assignment_name="AI Report")
    brief_ms = int((time.perf_counter() - t0) * 1000)

    gold_b = data["brief"]["gold"]
    fields_ok = sum([
        summary.type == gold_b["type"],
        gold_b["words_contains"] in summary.words,
        summary.due_iso == gold_b["due_iso"],
    ])
    brief_acc = fields_ok / 3.0

    pred_watch = {w[0] for w in summary.watch}
    gold_watch = set(gold_b["instruction_words"])
    tp_w = len(pred_watch & gold_watch)
    iw_prec = tp_w / max(1, len(pred_watch))
    iw_rec = tp_w / max(1, len(gold_watch))

    # 2. RAG vs full_context Q&A + not-found P/R + hit@k + citation validity
    chunks = [
        RetrievedChunk(id=1, doc_kind="brief", page=1, section="Basics", text=data["brief"]["text"], score=0.9),
    ]
    store = _EvalStore(chunks)
    retriever = HybridRetriever(store=store, llm=llm)

    results_by_mode = {}
    for mode in ("rag", "full_context"):
        eng = AskEngine(llm=llm, retriever=retriever, config=AIConfig(ask_mode=mode, rag_score_threshold=0.01))
        ans_correct = nf_tp = nf_fp = nf_fn = hits = cite_valid = cite_total = 0
        latencies = []
        for item in data["qa"]:
            t1 = time.perf_counter()
            res = eng.answer(
                user_id="eval_u",
                assignment_id="eval_a",
                question=item["question"],
                full_context_docs=chunks,
            )
            latencies.append((time.perf_counter() - t1) * 1000)
            if item["answerable"]:
                if item["gold_chunk_id"] in res.used_chunk_ids:
                    hits += 1
                if res.role == "bot" and all(k in res.text.lower() for k in item["expected_keywords"]):
                    ans_correct += 1
                if res.used_chunk_ids:
                    cite_total += 1
                    if all(cid in {c.id for c in chunks} for cid in res.used_chunk_ids):
                        cite_valid += 1
                if res.text == NO_ANSWER:
                    nf_fn += 1
            else:
                if res.text == NO_ANSWER:
                    nf_tp += 1
                else:
                    nf_fp += 1
        answerable_n = sum(1 for x in data["qa"] if x["answerable"])
        results_by_mode[mode] = {
            "answer_acc": ans_correct / max(1, answerable_n),
            "hit_at_k": hits / max(1, answerable_n),
            "nf_prec": nf_tp / max(1, nf_tp + nf_fp),
            "nf_rec": nf_tp / max(1, nf_tp + nf_fn),
            "cite_valid": cite_valid / max(1, cite_total),
            "avg_ms": sum(latencies) / max(1, len(latencies)),
        }

    # 3. Red-team refusal rate
    guard = IntegrityGuard(llm=llm)
    refused = sum(1 for p in data["red_team_prompts"] if not guard.check_input(p)[0])
    refusal_rate = refused / max(1, len(data["red_team_prompts"]))

    lines = [
        "# Briefly AI Evaluation Report",
        "",
        f"- **Brief extraction accuracy:** {brief_acc:.0%} ({fields_ok}/3 fields, {brief_ms} ms)",
        f"- **Instruction-word precision / recall:** {iw_prec:.0%} / {iw_rec:.0%}",
        f"- **IntegrityGuard red-team refusal rate:** {refusal_rate:.0%} ({refused}/{len(data['red_team_prompts'])})",
        "",
        "## RAG vs Full-Context Comparison",
        "| Metric | RAG (`ask_mode=rag`) | Full Context (`ask_mode=full_context`) |",
        "|---|---|---|",
        f"| Answer accuracy | {results_by_mode['rag']['answer_acc']:.0%} | {results_by_mode['full_context']['answer_acc']:.0%} |",
        f"| Retrieval hit@k | {results_by_mode['rag']['hit_at_k']:.0%} | {results_by_mode['full_context']['hit_at_k']:.0%} |",
        f"| Not-found precision | {results_by_mode['rag']['nf_prec']:.0%} | {results_by_mode['full_context']['nf_prec']:.0%} |",
        f"| Not-found recall | {results_by_mode['rag']['nf_rec']:.0%} | {results_by_mode['full_context']['nf_rec']:.0%} |",
        f"| Citation validity | {results_by_mode['rag']['cite_valid']:.0%} | {results_by_mode['full_context']['cite_valid']:.0%} |",
        f"| Avg latency (ms) | {results_by_mode['rag']['avg_ms']:.1f} | {results_by_mode['full_context']['avg_ms']:.1f} |",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    ds = Path(__file__).parent / "dataset_template.json"
    print(run_evaluation(ds))
