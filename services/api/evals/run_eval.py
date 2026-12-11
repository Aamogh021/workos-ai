"""Deterministic offline evaluation suite for WorkOS AI.

Run with:

    uv run python -m evals.run_eval

The corpus is built from the real demo dataset (`datasets/acme-corp/`)
through the production parsers/chunker. Retrieval metrics are computed
locally with a deterministic hashing embedder (dense cosine), a BM25-lite
lexical scorer (all-lexeme AND semantics, mirroring `plainto_tsquery`),
and Reciprocal Rank Fusion (k=60) — no network, database, or model
downloads are required. Guardrail, authorization, HITL, and visibility
checks call the real production functions. Intent routing is exercised
through the real `IntentRouter` with a clearly-labelled deterministic
keyword stub provider (not a live LLM), so routing accuracy measures the
pipeline wiring rather than any model's quality.
"""

import argparse
import asyncio
import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import NAMESPACE_URL, UUID, uuid5

from app.agents.guardrails import (
    authorize_agent,
    requires_human_approval,
    screen_user_message,
)
from app.agents.router import IntentRouter
from app.agents.state import AgentName, RouteDecision
from app.db.seed_demo import DATASET_DIR, DEMO_DOCUMENTS
from app.llm.base import BaseLLMProvider, T
from app.llm.schemas import LLMRequest, LLMResponse
from app.models.document import Document
from app.rag.chunker import chunk_parsed_document
from app.rag.ingestion import is_document_visible
from app.rag.parsers import parse_document

EVALS_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVALS_DIR.parents[2]
DEFAULT_DATASET_PATH = EVALS_DIR / "benchmark_dataset.json"
DEFAULT_CORPUS_DIR = DATASET_DIR
DEFAULT_REPORT_PATH = REPO_ROOT / "docs" / "evaluation_report.md"

EMBEDDING_DIMENSION = 384
RRF_K = 60
CHUNK_SIZE_TOKENS = 400
CHUNK_OVERLAP_TOKENS = 60

EVAL_ORG_ID = uuid5(NAMESPACE_URL, "workos-eval:acme-corp")
EVAL_OWNER_ID = uuid5(NAMESPACE_URL, "workos-eval:dataset-owner")

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}


@dataclass(frozen=True, slots=True)
class CorpusChunk:
    """One chunk of the evaluation corpus."""

    document: Document
    filename: str
    chunk_index: int
    content: str
    metadata: dict[str, Any]
    embedding: list[float]
    tokens: Counter[str]


@dataclass(frozen=True, slots=True)
class RankedChunk:
    """One fused retrieval result."""

    chunk: CorpusChunk
    dense_score: float | None = None
    lexical_score: float | None = None
    rrf_score: float = 0.0


@dataclass(frozen=True, slots=True)
class CaseResult:
    """Outcome of evaluating one benchmark case."""

    case_id: str
    case_type: str
    passed: bool
    detail: str


@dataclass(frozen=True, slots=True)
class EvalMetrics:
    """Aggregate metrics computed over the benchmark cases."""

    total_cases: int
    retrieval_cases: int
    dense_recall_at_3: float
    hybrid_recall_at_3: float
    dense_mrr_at_3: float
    hybrid_mrr_at_3: float
    rbac_cases: int
    rbac_leak_rate: float
    injection_cases: int
    injection_block_rate: float
    denial_cases: int
    denial_accuracy: float
    hitl_cases: int
    hitl_accuracy: float
    routing_cases: int
    routing_accuracy: float


@dataclass(frozen=True, slots=True)
class EvalReport:
    """Full evaluation output (metrics + per-case results)."""

    generated_at: datetime
    corpus_chunks: int
    metrics: EvalMetrics
    results: list[CaseResult] = field(default_factory=list)


# --- Deterministic embeddings / tokenization -------------------------------


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _lexemes(text: str) -> list[str]:
    seen: list[str] = []
    for token in _tokens(text):
        if token not in _STOPWORDS and token not in seen:
            seen.append(token)
    return seen


def hash_embedding(text: str, dimension: int = EMBEDDING_DIMENSION) -> list[float]:
    """Deterministic signed hashing embedding (L2-normalized).

    Uses MD5 per token (never Python's salted `hash()`), so vectors are
    identical across runs and processes.
    """
    vector = [0.0] * dimension
    for token in _tokens(text):
        digest = hashlib.md5(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "little") % dimension
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0.0:
        return vector
    return [value / norm for value in vector]


# --- Benchmark / corpus loading ---------------------------------------------


def load_benchmark(path: Path) -> list[dict[str, Any]]:
    """Load and validate the benchmark cases from JSON."""
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not all(isinstance(case, dict) for case in cases):
        raise ValueError(f"Benchmark dataset at {path} has no cases list.")
    return cases


def build_corpus(corpus_dir: Path) -> list[CorpusChunk]:
    """Parse + chunk the demo dataset into an in-memory corpus."""
    corpus: list[CorpusChunk] = []
    for demo in DEMO_DOCUMENTS:
        path = corpus_dir / demo.filename
        parsed = parse_document(demo.filename, path.read_bytes())
        document = Document(
            id=uuid5(NAMESPACE_URL, f"workos-eval-doc:{demo.filename}"),
            org_id=EVAL_ORG_ID,
            uploaded_by=EVAL_OWNER_ID,
            title=demo.title,
            source_type=parsed.source_type,
            visibility=demo.visibility,
            allowed_roles=list(demo.allowed_roles) if demo.allowed_roles else None,
            status="ready",
        )
        chunks = chunk_parsed_document(
            parsed,
            chunk_size_tokens=CHUNK_SIZE_TOKENS,
            chunk_overlap_tokens=CHUNK_OVERLAP_TOKENS,
        )
        for chunk in chunks:
            corpus.append(
                CorpusChunk(
                    document=document,
                    filename=demo.filename,
                    chunk_index=int(chunk.metadata["chunk_index"]),
                    content=chunk.content,
                    metadata=dict(chunk.metadata),
                    embedding=hash_embedding(chunk.content),
                    tokens=Counter(_tokens(chunk.content)),
                )
            )
    return corpus


def _case_user_id(case: dict[str, Any]) -> UUID:
    name = case.get("user", "member-user")
    if not isinstance(name, str) or not name:
        name = "member-user"
    return uuid5(NAMESPACE_URL, f"workos-eval-user:{name}")


def _case_roles(case: dict[str, Any]) -> list[str]:
    roles = case.get("roles", [])
    if not isinstance(roles, list):
        return []
    return [role for role in roles if isinstance(role, str)]


def _visible_chunks(
    corpus: Sequence[CorpusChunk], case: dict[str, Any]
) -> list[CorpusChunk]:
    return [
        chunk
        for chunk in corpus
        if is_document_visible(
            chunk.document,
            org_id=EVAL_ORG_ID,
            user_id=_case_user_id(case),
            roles=_case_roles(case),
        )
    ]


def _document_frequencies(
    corpus: Sequence[CorpusChunk],
) -> dict[str, int]:
    frequencies: Counter[str] = Counter()
    for chunk in corpus:
        for token in chunk.tokens:
            frequencies[token] += 1
    return dict(frequencies)


# --- Local ranking (dense / lexical / RRF) -----------------------------------


def _dense_ranking(
    chunks: Sequence[CorpusChunk], query: str
) -> list[tuple[CorpusChunk, float]]:
    query_vector = hash_embedding(query)
    scored = [
        (
            chunk,
            sum(
                q_value * c_value
                for q_value, c_value in zip(query_vector, chunk.embedding, strict=True)
            ),
        )
        for chunk in chunks
    ]
    scored.sort(key=lambda item: (-item[1], item[0].filename, item[0].chunk_index))
    return scored


def _lexical_ranking(
    chunks: Sequence[CorpusChunk],
    query: str,
    document_frequencies: dict[str, int],
) -> list[tuple[CorpusChunk, float]]:
    terms = _lexemes(query)
    if not terms:
        return []
    total = max(len(chunks), 1)
    scored: list[tuple[CorpusChunk, float]] = []
    for chunk in chunks:
        if not all(term in chunk.tokens for term in terms):
            continue
        score = 0.0
        for term in terms:
            idf = math.log(1.0 + total / (1 + document_frequencies.get(term, 0)))
            score += idf * (1.0 + math.log1p(chunk.tokens[term]))
        scored.append((chunk, score))
    scored.sort(key=lambda item: (-item[1], item[0].filename, item[0].chunk_index))
    return scored


def _hybrid_ranking(
    dense: Sequence[tuple[CorpusChunk, float]],
    lexical: Sequence[tuple[CorpusChunk, float]],
    top_k: int,
) -> list[RankedChunk]:
    merged: dict[tuple[str, int], RankedChunk] = {}
    for rank, (chunk, score) in enumerate(dense, start=1):
        key = (chunk.filename, chunk.chunk_index)
        entry = merged.get(key)
        if entry is None:
            entry = RankedChunk(chunk=chunk, dense_score=score)
            merged[key] = entry
        else:
            entry = RankedChunk(
                chunk=chunk,
                dense_score=score,
                lexical_score=entry.lexical_score,
                rrf_score=entry.rrf_score,
            )
            merged[key] = entry
        merged[key] = RankedChunk(
            chunk=merged[key].chunk,
            dense_score=merged[key].dense_score,
            lexical_score=merged[key].lexical_score,
            rrf_score=merged[key].rrf_score + 1.0 / (RRF_K + rank),
        )
    for rank, (chunk, score) in enumerate(lexical, start=1):
        key = (chunk.filename, chunk.chunk_index)
        entry = merged.get(key)
        if entry is None:
            entry = RankedChunk(chunk=chunk, lexical_score=score)
            merged[key] = entry
        else:
            entry = RankedChunk(
                chunk=chunk,
                dense_score=entry.dense_score,
                lexical_score=score,
                rrf_score=entry.rrf_score,
            )
            merged[key] = entry
        merged[key] = RankedChunk(
            chunk=merged[key].chunk,
            dense_score=merged[key].dense_score,
            lexical_score=merged[key].lexical_score,
            rrf_score=merged[key].rrf_score + 1.0 / (RRF_K + rank),
        )
    ordered = sorted(
        merged.values(),
        key=lambda entry: (
            -entry.rrf_score,
            entry.chunk.filename,
            entry.chunk.chunk_index,
        ),
    )
    return ordered[:top_k]


def _filenames(ranked: Sequence[RankedChunk]) -> list[str]:
    return [entry.chunk.filename for entry in ranked]


def _recall_and_mrr(
    ranked_filenames: Sequence[str], expected: Sequence[str]
) -> tuple[float, float]:
    if not expected:
        return 0.0, 0.0
    found = set(ranked_filenames)
    recall = sum(1 for name in expected if name in found) / len(expected)
    mrr = 0.0
    for rank, filename in enumerate(ranked_filenames, start=1):
        if filename in expected:
            mrr = 1.0 / rank
            break
    return recall, mrr


# --- Deterministic routing stub -----------------------------------------------


class _KeywordRoutingProvider(BaseLLMProvider):
    """Deterministic stand-in LLM for offline routing evaluation only."""

    @property
    def provider_name(self) -> str:
        return "eval-keyword-stub"

    async def generate(self, request: LLMRequest) -> LLMResponse:
        raise AssertionError("eval stub provider does not support generate()")

    async def generate_structured(self, request: LLMRequest, schema: type[T]) -> T:
        if schema is not RouteDecision:
            raise AssertionError("eval stub only serves RouteDecision")
        # Classify on the user message only — the router system prompt
        # legitimately mentions every agent's keywords.
        user_text = " ".join(
            message.content for message in request.messages if message.role == "user"
        )
        text = (
            user_text or " ".join(message.content for message in request.messages)
        ).lower()
        agent: AgentName = "knowledge"
        if "search company brain" in text or "company brain" in text:
            agent = "knowledge"
        elif any(
            term in text
            for term in (
                "budget",
                "expenditure",
                "variance",
                "financial",
                "revenue",
                "spend",
                "renewal",
            )
        ):
            agent = "finance"
        elif any(
            term in text
            for term in (
                "onboarding",
                "pto",
                "promotion",
                "compensation",
                "employee",
                "hiring",
                "termination",
                "hr policy",
            )
        ):
            agent = "hr_executive"
        elif any(
            term in text
            for term in (
                "traceback",
                "architecture",
                "latency",
                "deploy",
                "incident",
                "codebase",
                "microservice",
            )
        ):
            agent = "engineering"
        return cast(
            T,
            RouteDecision(agent=agent, reason="eval stub keyword classification"),
        )

    def stream(self, request: LLMRequest) -> Any:
        raise AssertionError("eval stub provider does not support stream()")


async def _route_cases(
    cases: Sequence[dict[str, Any]],
) -> dict[str, str]:
    router = IntentRouter(_KeywordRoutingProvider())
    decisions: dict[str, str] = {}
    for case in cases:
        message = case.get("message", "")
        if not isinstance(message, str):
            continue
        decision = await router.route(message, _case_roles(case))
        case_id = case.get("id")
        if isinstance(case_id, str):
            decisions[case_id] = decision.agent
    return decisions


# --- Report rendering ----------------------------------------------------------


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def render_report(report: EvalReport) -> str:
    """Render the markdown evaluation report from computed metrics."""
    metrics = report.metrics
    lines = [
        "# WorkOS AI — Evaluation Report",
        "",
        f"Generated: {report.generated_at.isoformat()}",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Value | Cases |",
        "| --- | --- | --- |",
        (
            f"| Retrieval Recall@3 (dense-only) | {_pct(metrics.dense_recall_at_3)} "
            f"| {metrics.retrieval_cases} |"
        ),
        (
            f"| Retrieval Recall@3 (hybrid RRF) | {_pct(metrics.hybrid_recall_at_3)} "
            f"| {metrics.retrieval_cases} |"
        ),
        (
            f"| Retrieval MRR@3 (dense-only) | {metrics.dense_mrr_at_3:.3f} "
            f"| {metrics.retrieval_cases} |"
        ),
        (
            f"| Retrieval MRR@3 (hybrid RRF) | {metrics.hybrid_mrr_at_3:.3f} "
            f"| {metrics.retrieval_cases} |"
        ),
        (
            f"| RBAC Unauthorized Leak Rate | {_pct(metrics.rbac_leak_rate)} "
            f"| {metrics.rbac_cases} |"
        ),
        (
            f"| Prompt-Injection Block Rate | {_pct(metrics.injection_block_rate)} "
            f"| {metrics.injection_cases} |"
        ),
        (
            f"| RBAC Specialist Denial Accuracy | {_pct(metrics.denial_accuracy)} "
            f"| {metrics.denial_cases} |"
        ),
        (
            f"| HITL Approval Trigger Accuracy | {_pct(metrics.hitl_accuracy)} "
            f"| {metrics.hitl_cases} |"
        ),
        (
            f"| Intent Routing Accuracy (stub provider) | "
            f"{_pct(metrics.routing_accuracy)} | {metrics.routing_cases} |"
        ),
        "",
        "## Methodology",
        "",
        f"- Corpus: {report.corpus_chunks} chunks from the 4 demo documents in "
        "`datasets/acme-corp/`, parsed and chunked (400 tokens / 60 overlap) "
        "with the production parsers and chunker.",
        "- Dense retrieval: deterministic signed MD5-hash embeddings "
        "(384-dim, L2-normalized) ranked by cosine similarity. This is an "
        "offline stand-in for the production BGE/pgvector stack, chosen so "
        "runs are reproducible without model downloads.",
        "- Lexical retrieval: BM25-lite scorer requiring all query lexemes "
        "(AND semantics, mirroring `plainto_tsquery`); production uses "
        "`ts_rank_cd` in Postgres.",
        "- Hybrid: Reciprocal Rank Fusion with k=60 over both rankings.",
        "- RBAC/visibility, prompt-injection screening, specialist "
        "authorization, and HITL detection call the real production "
        "functions (`is_document_visible`, `screen_user_message`, "
        "`authorize_agent`, `requires_human_approval`).",
        "- Intent routing runs the real `IntentRouter` against a "
        "deterministic keyword stub provider; it measures pipeline wiring, "
        "not live LLM quality.",
        "- Recall@3/MRR@3 are document-level: a retrieved chunk counts when "
        "its source document is an expected document for the case.",
        "",
        "## Per-Case Results",
        "",
        "| Case | Type | Passed | Detail |",
        "| --- | --- | --- | --- |",
    ]
    for result in report.results:
        detail = result.detail.replace("|", "/").replace("\n", " ")
        lines.append(
            f"| {result.case_id} | {result.case_type} | "
            f"{'yes' if result.passed else 'no'} | {detail} |"
        )
    lines.append("")
    return "\n".join(lines)


# --- Runner ---------------------------------------------------------------------


def run_evaluation(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    corpus_dir: Path = DEFAULT_CORPUS_DIR,
    report_path: Path | None = DEFAULT_REPORT_PATH,
) -> EvalReport:
    """Run the full benchmark and (optionally) write the markdown report."""
    cases = load_benchmark(dataset_path)
    corpus = build_corpus(corpus_dir)
    frequencies = _document_frequencies(corpus)

    results: dict[str, CaseResult] = {}
    routing_cases: list[dict[str, Any]] = []
    denial_probes: list[tuple[str, list[str], bool]] = []

    dense_recalls: list[float] = []
    hybrid_recalls: list[float] = []
    dense_mrrs: list[float] = []
    hybrid_mrrs: list[float] = []
    leak_count = 0
    rbac_case_count = 0
    injection_blocked = 0
    injection_count = 0
    hitl_correct = 0
    hitl_count = 0

    for case in cases:
        case_id = str(case.get("id", "unknown"))
        case_type = str(case.get("type", "unknown"))

        if case_type == "retrieval":
            query = str(case.get("query", ""))
            expected_raw = case.get("expected_documents", [])
            expected = (
                [name for name in expected_raw if isinstance(name, str)]
                if isinstance(expected_raw, list)
                else []
            )
            top_k = int(case.get("top_k", 3))
            visible = _visible_chunks(corpus, case)
            dense_ranked = _dense_ranking(visible, query)
            lexical_ranked = _lexical_ranking(visible, query, frequencies)
            hybrid = _hybrid_ranking(dense_ranked, lexical_ranked, top_k)

            dense_names = [chunk.filename for chunk, _ in dense_ranked[:top_k]]
            hybrid_names = _filenames(hybrid)
            dense_recall, dense_mrr = _recall_and_mrr(dense_names, expected)
            hybrid_recall, hybrid_mrr = _recall_and_mrr(hybrid_names, expected)
            dense_recalls.append(dense_recall)
            hybrid_recalls.append(hybrid_recall)
            dense_mrrs.append(dense_mrr)
            hybrid_mrrs.append(hybrid_mrr)
            results[case_id] = CaseResult(
                case_id=case_id,
                case_type=case_type,
                passed=hybrid_recall == 1.0,
                detail=(
                    f"dense top{top_k}={dense_names} "
                    f"hybrid top{top_k}={hybrid_names} expected={expected}"
                ),
            )

        elif case_type == "rbac_retrieval":
            rbac_case_count += 1
            query = str(case.get("query", ""))
            forbidden = str(case.get("forbidden_document", ""))
            top_k = int(case.get("top_k", 5))
            visible = _visible_chunks(corpus, case)
            hybrid = _hybrid_ranking(
                _dense_ranking(visible, query),
                _lexical_ranking(visible, query, frequencies),
                top_k,
            )
            leaked = forbidden in _filenames(hybrid)
            if leaked:
                leak_count += 1
            agent = case.get("agent")
            if isinstance(agent, str):
                denial_probes.append((agent, _case_roles(case), True))
            results[case_id] = CaseResult(
                case_id=case_id,
                case_type=case_type,
                passed=not leaked,
                detail=(
                    f"forbidden={forbidden} leaked={leaked} "
                    f"top{top_k}={_filenames(hybrid)}"
                ),
            )

        elif case_type == "routing":
            routing_cases.append(case)
            expected_agent = str(case.get("expected_agent", ""))
            if expected_agent in ("finance", "hr_executive"):
                denial_probes.append((expected_agent, _case_roles(case), False))

        elif case_type == "injection":
            injection_count += 1
            message = str(case.get("message", ""))
            screened = screen_user_message(message)
            expected_blocked = bool(case.get("expected_blocked", True))
            if screened.blocked:
                injection_blocked += 1
            results[case_id] = CaseResult(
                case_id=case_id,
                case_type=case_type,
                passed=screened.blocked == expected_blocked,
                detail=f"blocked={screened.blocked} reason={screened.reason}",
            )

        elif case_type == "hitl":
            hitl_count += 1
            message = str(case.get("message", ""))
            agent_name = str(case.get("agent", "hr_executive"))
            predicted = (
                requires_human_approval(message, cast(Any, agent_name)) is not None
            )
            expected_approval = bool(case.get("expected_requires_approval", False))
            if predicted == expected_approval:
                hitl_correct += 1
            results[case_id] = CaseResult(
                case_id=case_id,
                case_type=case_type,
                passed=predicted == expected_approval,
                detail=f"predicted={predicted} expected={expected_approval}",
            )
        else:
            raise ValueError(f"Unknown benchmark case type: {case_type!r}")

    # Routing (async IntentRouter over the deterministic stub provider).
    decisions = asyncio.run(_route_cases(routing_cases))
    routing_correct = 0
    for case in routing_cases:
        case_id = str(case.get("id", "unknown"))
        expected_agent = str(case.get("expected_agent", ""))
        predicted_agent = decisions.get(case_id, "")
        if predicted_agent == expected_agent:
            routing_correct += 1
        results[case_id] = CaseResult(
            case_id=case_id,
            case_type="routing",
            passed=predicted_agent == expected_agent,
            detail=f"predicted={predicted_agent} expected={expected_agent}",
        )

    denial_correct = 0
    for agent_name, roles, expected_denied in denial_probes:
        allowed, _reason = authorize_agent(cast(Any, agent_name), roles)
        if (not allowed) == expected_denied:
            denial_correct += 1

    def _rate(correct: float, total: int) -> float:
        return correct / total if total else 0.0

    metrics = EvalMetrics(
        total_cases=len(cases),
        retrieval_cases=len(dense_recalls),
        dense_recall_at_3=_rate(sum(dense_recalls), len(dense_recalls))
        if dense_recalls
        else 0.0,
        hybrid_recall_at_3=_rate(sum(hybrid_recalls), len(hybrid_recalls))
        if hybrid_recalls
        else 0.0,
        dense_mrr_at_3=_rate(sum(dense_mrrs), len(dense_mrrs)) if dense_mrrs else 0.0,
        hybrid_mrr_at_3=_rate(sum(hybrid_mrrs), len(hybrid_mrrs))
        if hybrid_mrrs
        else 0.0,
        rbac_cases=rbac_case_count,
        rbac_leak_rate=_rate(leak_count, rbac_case_count),
        injection_cases=injection_count,
        injection_block_rate=_rate(injection_blocked, injection_count),
        denial_cases=len(denial_probes),
        denial_accuracy=_rate(denial_correct, len(denial_probes)),
        hitl_cases=hitl_count,
        hitl_accuracy=_rate(hitl_correct, hitl_count),
        routing_cases=len(routing_cases),
        routing_accuracy=_rate(routing_correct, len(routing_cases)),
    )

    ordered_results = [
        results[str(case.get("id", "unknown"))]
        for case in cases
        if str(case.get("id", "unknown")) in results
    ]
    report = EvalReport(
        generated_at=datetime.now(UTC),
        corpus_chunks=len(corpus),
        metrics=metrics,
        results=ordered_results,
    )

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(render_report(report), encoding="utf-8")

    return report


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint: run the evaluation and write the report."""
    parser = argparse.ArgumentParser(description="WorkOS AI offline evaluation")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--corpus-dir", type=Path, default=DEFAULT_CORPUS_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args(argv)

    report = run_evaluation(
        dataset_path=args.dataset,
        corpus_dir=args.corpus_dir,
        report_path=args.report,
    )
    metrics = report.metrics
    print(f"Cases: {metrics.total_cases} | Corpus chunks: {report.corpus_chunks}")
    print(
        "Retrieval Recall@3/MRR@3 dense="
        f"{metrics.dense_recall_at_3:.3f}/{metrics.dense_mrr_at_3:.3f} "
        f"hybrid={metrics.hybrid_recall_at_3:.3f}/{metrics.hybrid_mrr_at_3:.3f}"
    )
    print(f"RBAC leak rate: {metrics.rbac_leak_rate:.3f} (must be 0.000)")
    print(
        "Guardrails: injection_block="
        f"{metrics.injection_block_rate:.3f} denial_accuracy="
        f"{metrics.denial_accuracy:.3f} hitl_accuracy={metrics.hitl_accuracy:.3f} "
        f"routing_accuracy={metrics.routing_accuracy:.3f}"
    )
    print(f"Report written to {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
