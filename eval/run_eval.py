import argparse
import contextlib
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import ValidationError
import requests

from src import tracing
from src.receipt_agent_loop import run_agent
from src.skills.schema import DirectAnswerOutcome, SearchReceiptsArguments


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GOLDEN_FILE = ROOT / "eval" / "golden.jsonl"
DEFAULT_RESULTS_DIR = ROOT / "eval" / "results"
DEFAULT_PROGRESS_FILE = ROOT / "data" / "ingestion_progress.jsonl"
NORMAL_TRACE_FILE = ROOT / "logs" / "traces.jsonl"
SCORER_VERSION = "1.2"
RETRIEVAL_K = 5
CONNECTIVITY_ERROR_LIMIT = 3
TRACE_REQUIRED_FIELDS = {
    "timestamp",
    "question",
    "skill",
    "arguments",
    "latency_ms",
    "retrieved_receipt_ids",
    "answer",
    "errors",
}
NO_MATCH_PATTERNS = (
    re.compile(r"\bnone\b", re.IGNORECASE),
    re.compile(r"\bno\s+(?:(?:matching|saved)\s+)?receipts?\b", re.IGNORECASE),
    re.compile(
        r"\bnone\s+of\s+(?:(?:the|my)\s+)?(?:saved\s+)?receipts?\s+"
        r"(?:contain|include|match|has|have|show)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bcould(?:\s+not|n't)\s+find\b", re.IGNORECASE),
    re.compile(r"\bnot\s+found\b", re.IGNORECASE),
    re.compile(r"\bno\s+results?\b", re.IGNORECASE),
    re.compile(r"\bdoes(?:n't|\s+not)\s+appear\b", re.IGNORECASE),
)
UNAVAILABLE_PATTERNS = (
    re.compile(
        r"\b(?:cannot|can't|could not|couldn't|unable to)\s+"
        r"(?:be\s+)?(?:answered|determined|found|provided|identified|predicted|known|confirmed)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:unavailable|missing|not available|not recorded|not labeled|"
        r"not included|not provided|not supported|outside the available data|not found)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bno(?:\s+\w+){0,2}\s+(?:information|data|details|records?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bno\s+(?:saved\s+)?receipts?\s+supports?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:do|does|did)\s+not\s+(?:include|contain|provide|record|label|show)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:don't|doesn't|didn't)\s+(?:include|contain|provide|record|label|show)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:information|data|details|records?)\s+(?:is|are)\s+"
        r"(?:none|unavailable|missing|not available|not found|not provided)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:not enough|insufficient)\s+(?:information|data|details)\b", re.IGNORECASE),
    re.compile(r"\b(?:cannot|can't|could not|couldn't)\s+determine\b", re.IGNORECASE),
)
RECEIPT_ID_PATTERN = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
NUMBER_PATTERN = re.compile(r"(?<![\w.,])[-+]?\d(?:[\d.,]*\d)?(?![\w,]|\.\d)")
NUMBER_WORDS = (
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
    r"eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|hundred|thousand|million|billion)"
)
SPENDING_AMOUNT_PATTERN = re.compile(
    r"\b(?:spend(?:ing)?|spent|amount|total|cost|price|paid)\b"
    r"(?:\s+(?:was|is|of|to|equals|about|approximately))?\s*[:=]?\s*"
    r"(?:rp|idr|usd|eur|gbp|\$|€|£)?\s*[-+]?\d[\d.,]*"
    r"|(?:rp|idr|usd|eur|gbp|\$|€|£)\s*[-+]?\d[\d.,]*"
    r"|[-+]?\d[\d.,]*\s*(?:rp|idr|usd|eur|gbp|rupiah|dollars?|euros?|"
    r"pounds?|won|yen)\b"
    r"|\b(?:spend(?:ing)?|spent|amount|total|cost|price|paid)\b"
    r"(?:\s+(?:was|is|of|to|equals|about|approximately))?\s+"
    + NUMBER_WORDS
    + r"(?:[\s-]+"
    + NUMBER_WORDS
    + r")*"
    r"(?:\s*(?:rp|idr|usd|eur|gbp|rupiah|dollars?|euros?|pounds?|won|yen))?\b",
    re.IGNORECASE,
)
LABEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
CONNECTIVITY_PATTERNS = (
    "connection refused",
    "failed to establish a new connection",
    "max retries exceeded",
    "connection timed out",
    "connection error",
    "connection aborted",
    "connection reset",
    "no route to host",
    "actively refused",
    "could not connect",
    "couldn't connect",
    "service unavailable",
)


class EvalCaseError(ValueError):
    """The harness could not obtain a trustworthy trace for one case."""


class ServiceUnavailableError(RuntimeError):
    """A required local service failed its preflight request."""


@dataclass(frozen=True)
class CaseScore:
    case_id: str
    system_error: bool
    system_error_messages: tuple[str, ...]
    routing_correct: bool
    answer_correct: bool
    citation_correct: bool
    recall_eligible: bool
    recall_correct: bool
    no_match_eligible: bool
    no_match_correct: bool


def validate_trace(case: dict[str, Any], trace: Any) -> dict[str, Any]:
    case_id = case.get("id", "<missing-id>")
    if not isinstance(trace, dict):
        raise EvalCaseError(f"{case_id}: trace must be a JSON object")

    missing = TRACE_REQUIRED_FIELDS - trace.keys()
    if missing:
        raise EvalCaseError(
            f"{case_id}: trace is missing required fields: {', '.join(sorted(missing))}"
        )

    if not isinstance(trace["timestamp"], str) or not trace["timestamp"]:
        raise EvalCaseError(f"{case_id}: trace timestamp must be a non-empty string")
    if trace["question"] != case.get("question"):
        raise EvalCaseError(f"{case_id}: trace question does not match the golden case")
    if not isinstance(trace["skill"], str) or not trace["skill"]:
        raise EvalCaseError(f"{case_id}: trace skill must be a non-empty string")
    if not isinstance(trace["arguments"], dict):
        raise EvalCaseError(f"{case_id}: trace arguments must be a JSON object")
    if not isinstance(trace["latency_ms"], dict):
        raise EvalCaseError(f"{case_id}: trace latency_ms must be a JSON object")
    for stage in ("routing", "retrieval", "generation"):
        value = trace["latency_ms"].get(stage)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise EvalCaseError(
                f"{case_id}: trace latency_ms.{stage} must be a finite non-negative number"
            )
    if not isinstance(trace["retrieved_receipt_ids"], list) or not all(
        isinstance(receipt_id, str)
        for receipt_id in trace["retrieved_receipt_ids"]
    ):
        raise EvalCaseError(f"{case_id}: retrieved_receipt_ids must be a list of strings")
    if not isinstance(trace["answer"], str):
        raise EvalCaseError(f"{case_id}: trace answer must be a string")
    if not isinstance(trace["errors"], list) or not all(
        isinstance(error, str) for error in trace["errors"]
    ):
        raise EvalCaseError(f"{case_id}: trace errors must be a list of strings")
    return trace


def _arguments_match_schema(skill: str, arguments: dict[str, Any]) -> bool:
    if skill == "search_receipts":
        try:
            SearchReceiptsArguments.model_validate(arguments)
        except ValidationError:
            return False
        return True
    if skill == "direct_answer":
        if arguments:
            return False
        try:
            DirectAnswerOutcome.model_validate({"skill": skill})
        except ValidationError:
            return False
        return True
    return False


def _is_no_match_case(expected_answer: Any) -> bool:
    return (
        isinstance(expected_answer, str)
        and expected_answer.strip().casefold() == "no matching receipt"
    )


def _cited_receipt_ids(answer: str) -> set[str]:
    return {match.casefold() for match in RECEIPT_ID_PATTERN.findall(answer)}


def _number_candidates(token: str) -> set[Decimal]:
    sign = Decimal("-1") if token.startswith("-") else Decimal("1")
    unsigned = token.lstrip("+-")
    candidates: set[Decimal] = set()

    if "." in unsigned and "," in unsigned:
        decimal_separator = "." if unsigned.rfind(".") > unsigned.rfind(",") else ","
        grouping_separator = "," if decimal_separator == "." else "."
        normalized = unsigned.replace(grouping_separator, "")
        normalized = normalized.replace(decimal_separator, ".")
        try:
            candidates.add(sign * Decimal(normalized))
        except InvalidOperation:
            return set()
        return candidates

    separators = [separator for separator in (".", ",") if separator in unsigned]
    if not separators:
        try:
            return {sign * Decimal(unsigned)}
        except InvalidOperation:
            return set()

    separator = separators[0]
    pieces = unsigned.split(separator)
    if len(pieces) > 2:
        normalized = "".join(pieces)
        try:
            candidates.add(sign * Decimal(normalized))
        except InvalidOperation:
            pass
        return candidates

    try:
        candidates.add(sign * Decimal(".".join(pieces)))
    except InvalidOperation:
        pass
    if len(pieces[1]) == 3:
        try:
            candidates.add(sign * Decimal("".join(pieces)))
        except InvalidOperation:
            pass
    return candidates


def _answer_contains_number(answer: str, expected: int | float) -> bool:
    try:
        expected_decimal = Decimal(str(expected))
    except InvalidOperation:
        return False
    return any(
        expected_decimal in _number_candidates(match)
        for match in NUMBER_PATTERN.findall(answer)
    )


def _answer_matches(case: dict[str, Any], trace: dict[str, Any]) -> bool:
    expected = case["expected_answer_value"]
    answer = trace["answer"]

    if _is_no_match_case(expected):
        return any(pattern.search(answer) for pattern in NO_MATCH_PATTERNS) and not (
            _cited_receipt_ids(answer)
        )
    if isinstance(expected, str) and expected.startswith("UNANSWERABLE:"):
        indicates_unavailable = any(
            pattern.search(answer) for pattern in UNAVAILABLE_PATTERNS
        )
        states_no_amount = not SPENDING_AMOUNT_PATTERN.search(answer)
        return indicates_unavailable and states_no_amount
    if isinstance(expected, bool):
        expected_text = str(expected).casefold()
        return expected_text in answer.casefold()
    if isinstance(expected, (int, float, Decimal)):
        return _answer_contains_number(answer, expected)
    if not isinstance(expected, str):
        return str(expected).casefold() in answer.casefold()
    normalized_answer = " ".join(answer.casefold().split())
    normalized_expected = " ".join(expected.casefold().split())
    return bool(normalized_expected) and normalized_expected in normalized_answer


def _citation_is_correct(
    case: dict[str, Any],
    trace: dict[str, Any],
    known_receipt_ids: set[str],
) -> bool:
    cited_ids = _cited_receipt_ids(trace["answer"])
    supported_ids = {
        receipt_id.casefold() for receipt_id in case["expected_receipt_ids"]
    }
    return cited_ids <= known_receipt_ids and cited_ids <= supported_ids


def score_case(
    case: dict[str, Any],
    trace: Any,
    known_receipt_ids: set[str],
    k: int = RETRIEVAL_K,
) -> CaseScore:
    trace = validate_trace(case, trace)
    case_id = case["id"]
    system_errors = tuple(trace["errors"])
    system_error = bool(system_errors)
    expected_receipt_ids = {
        receipt_id.casefold() for receipt_id in case["expected_receipt_ids"]
    }
    retrieved_receipt_ids = {
        receipt_id.casefold()
        for receipt_id in trace["retrieved_receipt_ids"][:k]
    }
    recall_eligible = bool(expected_receipt_ids)
    no_match_eligible = _is_no_match_case(case["expected_answer_value"])
    routing_correct = (
        not system_error
        and trace["skill"] == case["expected_skill"]
        and _arguments_match_schema(trace["skill"], trace["arguments"])
    )
    return CaseScore(
        case_id=case_id,
        system_error=system_error,
        system_error_messages=system_errors,
        routing_correct=routing_correct,
        answer_correct=not system_error and _answer_matches(case, trace),
        citation_correct=(
            not system_error
            and _citation_is_correct(case, trace, known_receipt_ids)
        ),
        recall_eligible=recall_eligible,
        recall_correct=(
            not system_error
            and bool(expected_receipt_ids & retrieved_receipt_ids)
        ),
        no_match_eligible=no_match_eligible,
        no_match_correct=not system_error and _answer_matches(case, trace),
    )


def _metric(correct: int, total: int) -> dict[str, int | float | None]:
    return {
        "correct": correct,
        "total": total,
        "rate": correct / total if total else None,
    }


def summarize_scores(scores: list[CaseScore]) -> dict[str, Any]:
    return {
        "routing_accuracy": _metric(
            sum(score.routing_correct for score in scores),
            len(scores),
        ),
        "answer_correctness": _metric(
            sum(score.answer_correct for score in scores),
            len(scores),
        ),
        "recall_at_5": _metric(
            sum(score.recall_correct for score in scores if score.recall_eligible),
            sum(score.recall_eligible for score in scores),
        ),
        "citation_correctness": _metric(
            sum(score.citation_correct for score in scores),
            len(scores),
        ),
        "no_match_pass_rate": _metric(
            sum(score.no_match_correct for score in scores if score.no_match_eligible),
            sum(score.no_match_eligible for score in scores),
        ),
        "system_errors": {
            "count": sum(score.system_error for score in scores),
            "cases": [
                {
                    "case_id": score.case_id,
                    "errors": list(score.system_error_messages),
                }
                for score in scores
                if score.system_error
            ],
        },
    }


def load_golden_cases(path: Path = DEFAULT_GOLDEN_FILE) -> list[dict[str, Any]]:
    cases = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            case = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"Invalid JSON in {path} at line {line_number}: {error}"
            ) from error
        required = {
            "id",
            "question",
            "expected_skill",
            "expected_arguments",
            "expected_answer_value",
            "expected_receipt_ids",
        }
        if not isinstance(case, dict) or required - case.keys():
            raise ValueError(
                f"Golden case at line {line_number} is missing required fields"
            )
        cases.append(case)

    case_ids = [case["id"] for case in cases]
    if not all(isinstance(case_id, str) and case_id for case_id in case_ids):
        raise ValueError(f"Every golden case in {path} must have a non-empty string id")
    if len(set(case_ids)) != len(case_ids):
        raise ValueError(f"Golden case IDs in {path} must be unique")
    return cases


def load_known_receipt_ids(path: Path = DEFAULT_PROGRESS_FILE) -> set[str]:
    known_ids = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"Invalid JSON in {path} at line {line_number}: {error}"
            ) from error
        if record.get("status") == "success":
            receipt_id = record.get("receipt_id")
            if not isinstance(receipt_id, str) or not receipt_id:
                raise ValueError(
                    f"Successful receipt record at line {line_number} has no receipt_id"
                )
            known_ids.add(receipt_id.casefold())
    if not known_ids:
        raise ValueError(f"No successful receipt IDs found in {path}")
    return known_ids


def check_services() -> None:
    endpoints = (
        ("Qdrant", "http://localhost:6333/collections"),
        ("Ollama", "http://localhost:11434/api/tags"),
    )
    failures = []
    for service, url in endpoints:
        try:
            response = requests.get(url, timeout=3)
            response.raise_for_status()
        except requests.RequestException as error:
            failures.append(f"{service}: {error}")
    if failures:
        details = "; ".join(failures)
        raise ServiceUnavailableError(
            "Required local service preflight failed before any cases ran. "
            f"{details}. Start Docker/Qdrant on port 6333 and Ollama on port 11434."
        )


def _prepare_trace_file(label: str, custom_path: Path | None) -> Path:
    if not LABEL_PATTERN.fullmatch(label):
        raise ValueError("Label must contain only letters, digits, underscores, or hyphens")

    if custom_path is None:
        trace_path = (
            Path(tempfile.gettempdir())
            / "receipt-query-eval"
            / f"{date.today().isoformat()}_{label}_{uuid.uuid4().hex}.jsonl"
        )
    else:
        trace_path = custom_path
    resolved_path = trace_path.resolve()
    if resolved_path == NORMAL_TRACE_FILE.resolve():
        raise ValueError(
            "The eval trace path must not be logs/traces.jsonl; choose a separate per-run file"
        )
    if resolved_path.exists():
        raise FileExistsError(
            f"Eval trace file already exists; choose a new per-run path: {resolved_path}"
        )
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    with resolved_path.open("x", encoding="utf-8"):
        pass
    return resolved_path


def _read_case_trace(
    trace_path: Path,
    previous_size: int,
    case: dict[str, Any],
    run_error: str | None,
) -> dict[str, Any]:
    with trace_path.open("rb") as handle:
        handle.seek(previous_size)
        data = handle.read()
    if not data:
        detail = f"; run_agent raised {run_error}" if run_error else ""
        raise EvalCaseError(f"{case['id']}: no trace line was written{detail}")
    if not data.endswith(b"\n"):
        raise EvalCaseError(f"{case['id']}: trace line is incomplete")
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError as error:
        raise EvalCaseError(f"{case['id']}: trace is not valid UTF-8: {error}") from error
    if len(lines) != 1:
        raise EvalCaseError(
            f"{case['id']}: expected one new trace line, found {len(lines)}"
        )
    try:
        trace = json.loads(lines[0])
    except json.JSONDecodeError as error:
        raise EvalCaseError(f"{case['id']}: trace line is not valid JSON: {error}") from error
    trace = validate_trace(case, trace)
    if run_error and not trace["errors"]:
        trace["errors"] = [run_error]
    return trace


def _is_service_connectivity_error(errors: tuple[str, ...]) -> bool:
    text = " ".join(errors).casefold()
    return any(pattern in text for pattern in CONNECTIVITY_PATTERNS)


def _case_result(score: CaseScore, elapsed_seconds: float) -> dict[str, Any]:
    return {
        "case_id": score.case_id,
        "status": "system_error" if score.system_error else "scored",
        "elapsed_seconds": round(elapsed_seconds, 3),
        "routing_correct": score.routing_correct,
        "answer_correct": score.answer_correct,
        "recall_eligible": score.recall_eligible,
        "recall_correct": score.recall_correct if score.recall_eligible else None,
        "citation_correct": score.citation_correct,
        "no_match_eligible": score.no_match_eligible,
        "no_match_correct": (
            score.no_match_correct if score.no_match_eligible else None
        ),
        "system_errors": list(score.system_error_messages),
    }


def _scores_from_case_results(case_results: list[dict[str, Any]]) -> list[CaseScore]:
    scores = []
    for result in case_results:
        if result["status"] not in {"scored", "system_error"}:
            continue
        scores.append(CaseScore(
            case_id=result["case_id"],
            system_error=result["status"] == "system_error",
            system_error_messages=tuple(result["system_errors"]),
            routing_correct=result["routing_correct"],
            answer_correct=result["answer_correct"],
            citation_correct=result["citation_correct"],
            recall_eligible=result["recall_eligible"],
            recall_correct=result["recall_correct"] is True,
            no_match_eligible=result["no_match_eligible"],
            no_match_correct=result["no_match_correct"] is True,
        ))
    return scores


def _report_snapshot(
    *,
    label: str,
    case_ids: list[str],
    golden_sha256: str,
    scorer_sha256: str,
    case_results: list[dict[str, Any]],
    trace_files: list[str],
    aborted_reason: str | None,
    running: bool,
) -> dict[str, Any]:
    scores = _scores_from_case_results(case_results)
    eval_errors = [
        {"case_id": result["case_id"], "reason": result["reason"]}
        for result in case_results
        if result["status"] == "eval_error"
    ]
    system_errors = [
        {
            "case_id": score.case_id,
            "errors": list(score.system_error_messages),
        }
        for score in scores
        if score.system_error
    ]
    status = (
        "aborted"
        if aborted_reason
        else "running"
        if running
        else "completed_with_eval_errors"
        if eval_errors
        else "completed"
    )
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "label": label,
        "scorer_version": SCORER_VERSION,
        "golden_sha256": golden_sha256,
        "scorer_sha256": scorer_sha256,
        "status": status,
        "case_ids": case_ids,
        "golden_case_count": len(case_ids),
        "processed_case_count": len(case_results),
        "scored_case_count": 0 if aborted_reason else len(scores),
        "trace_file": trace_files[-1],
        "trace_files": trace_files,
        "metrics": None if aborted_reason else summarize_scores(scores),
        "eval_errors": {"count": len(eval_errors), "cases": eval_errors},
        "system_errors": {"count": len(system_errors), "cases": system_errors},
        "abort_reason": aborted_reason,
        "cases": case_results,
    }


def _write_checkpoint(result_path: Path, report: dict[str, Any]) -> None:
    result_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = result_path.with_name(result_path.name + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary_path, result_path)


def _load_resume_report(
    results_dir: Path,
    label: str,
    case_ids: list[str],
    golden_sha256: str,
    scorer_sha256: str,
) -> tuple[Path, dict[str, Any]]:
    candidates = []
    for result_path in results_dir.glob(f"*_{label}.json"):
        try:
            report = json.loads(result_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError(f"Cannot resume malformed report {result_path}: {error}") from error
        if report.get("label") == label and report.get("status") in {"running", "aborted"}:
            candidates.append((result_path, report))

    if len(candidates) != 1:
        raise ValueError(
            f"Expected exactly one incomplete report for label {label!r}; "
            f"found {len(candidates)}"
        )

    result_path, report = candidates[0]
    if report.get("golden_sha256") != golden_sha256:
        raise ValueError(
            "Cannot resume: the golden set hash differs from the saved checkpoint."
        )
    if report.get("scorer_sha256") != scorer_sha256:
        raise ValueError(
            "Cannot resume: the scorer implementation hash differs from the saved checkpoint."
        )
    if report.get("case_ids") != case_ids:
        raise ValueError(
            "Resume case selection differs from the saved checkpoint; use the same "
            "golden cases and order."
        )
    prior_results = report.get("cases")
    if not isinstance(prior_results, list):
        raise ValueError(f"Resume report has no valid case results: {result_path}")
    prior_ids = [result.get("case_id") for result in prior_results]
    if prior_ids != case_ids[:len(prior_ids)]:
        raise ValueError(
            "Resume report cases are not a completed prefix of the requested case order."
        )
    return result_path, report


def run_evaluation(
    cases: list[dict[str, Any]],
    *,
    label: str,
    known_receipt_ids: set[str],
    golden_sha256: str | None = None,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    trace_path: Path | None = None,
    resume: bool = False,
    service_check=None,
    agent_runner=None,
) -> tuple[dict[str, Any], Path]:
    if not LABEL_PATTERN.fullmatch(label):
        raise ValueError("Label must contain only letters, digits, underscores, or hyphens")
    if service_check is None:
        service_check = check_services
    if agent_runner is None:
        agent_runner = run_agent
    service_check()

    if golden_sha256 is None:
        canonical_golden = json.dumps(
            cases,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        golden_sha256 = hashlib.sha256(canonical_golden).hexdigest()
    scorer_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    case_ids = [case["id"] for case in cases]
    if len(set(case_ids)) != len(case_ids):
        raise ValueError("Selected golden case IDs must be unique")
    if resume:
        result_path, report = _load_resume_report(
            results_dir,
            label,
            case_ids,
            golden_sha256,
            scorer_sha256,
        )
        case_results = report["cases"]
        trace_files = report.get("trace_files", [report["trace_file"]])
    else:
        result_path = results_dir / f"{date.today().isoformat()}_{label}.json"
        if result_path.exists():
            raise FileExistsError(
                f"Eval results already exist; choose a new label or use --resume: {result_path}"
            )
        case_results = []
        trace_files = []

    actual_trace_path = _prepare_trace_file(label, trace_path)
    trace_files.append(str(actual_trace_path))
    report = _report_snapshot(
        label=label,
        case_ids=case_ids,
        golden_sha256=golden_sha256,
        scorer_sha256=scorer_sha256,
        case_results=case_results,
        trace_files=trace_files,
        aborted_reason=None,
        running=True,
    )
    _write_checkpoint(result_path, report)

    prior_trace_setting = tracing.TRACE_FILE
    prior_logging_setting = os.environ.get("TRACE_LOGGING")
    tracing.TRACE_FILE = actual_trace_path
    os.environ["TRACE_LOGGING"] = "1"

    scores = _scores_from_case_results(case_results)
    connectivity_streak = 0
    aborted_reason = None
    trace_offset = 0

    try:
        for case in cases[len(case_results):]:
            started = time.perf_counter()
            run_error = None
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    agent_runner(case["question"])
            except Exception as error:
                run_error = f"{type(error).__name__}: {error}"
            elapsed_seconds = time.perf_counter() - started

            try:
                trace = _read_case_trace(
                    actual_trace_path,
                    trace_offset,
                    case,
                    run_error,
                )
            except EvalCaseError as error:
                case_results.append({
                    "case_id": case["id"],
                    "status": "eval_error",
                    "elapsed_seconds": round(elapsed_seconds, 3),
                    "reason": str(error),
                })
                connectivity_streak = 0
                trace_offset = actual_trace_path.stat().st_size
                report = _report_snapshot(
                    label=label,
                    case_ids=case_ids,
                    golden_sha256=golden_sha256,
                    scorer_sha256=scorer_sha256,
                    case_results=case_results,
                    trace_files=trace_files,
                    aborted_reason=None,
                    running=True,
                )
                _write_checkpoint(result_path, report)
                print(f"{case['id']}: EVAL_ERROR ({elapsed_seconds:.3f}s)")
                continue

            trace_offset = actual_trace_path.stat().st_size
            score = score_case(case, trace, known_receipt_ids)
            scores.append(score)
            case_results.append(_case_result(score, elapsed_seconds))
            print(f"{case['id']}: {elapsed_seconds:.3f}s ({case_results[-1]['status']})")

            if score.system_error and _is_service_connectivity_error(
                score.system_error_messages
            ):
                connectivity_streak += 1
                if connectivity_streak >= CONNECTIVITY_ERROR_LIMIT:
                    aborted_reason = (
                        f"{connectivity_streak} consecutive cases reported a local "
                        "Qdrant/Ollama connection failure; stopping the evaluation."
                    )
            else:
                connectivity_streak = 0

            report = _report_snapshot(
                label=label,
                case_ids=case_ids,
                golden_sha256=golden_sha256,
                scorer_sha256=scorer_sha256,
                case_results=case_results,
                trace_files=trace_files,
                aborted_reason=aborted_reason,
                running=not aborted_reason,
            )
            _write_checkpoint(result_path, report)
            if aborted_reason:
                break
    finally:
        tracing.TRACE_FILE = prior_trace_setting
        if prior_logging_setting is None:
            os.environ.pop("TRACE_LOGGING", None)
        else:
            os.environ["TRACE_LOGGING"] = prior_logging_setting

    report = _report_snapshot(
        label=label,
        case_ids=case_ids,
        golden_sha256=golden_sha256,
        scorer_sha256=scorer_sha256,
        case_results=case_results,
        trace_files=trace_files,
        aborted_reason=aborted_reason,
        running=False,
    )
    _write_checkpoint(result_path, report)

    return report, result_path


def _select_cases(
    cases: list[dict[str, Any]],
    case_ids: list[str] | None,
) -> list[dict[str, Any]]:
    if not case_ids:
        return cases
    cases_by_id = {case["id"]: case for case in cases}
    unknown_ids = [case_id for case_id in case_ids if case_id not in cases_by_id]
    if unknown_ids:
        raise ValueError(f"Unknown golden case IDs: {', '.join(unknown_ids)}")
    if len(set(case_ids)) != len(case_ids):
        raise ValueError("A case ID may be selected only once")
    return [cases_by_id[case_id] for case_id in case_ids]


def _print_report(report: dict[str, Any], result_path: Path) -> None:
    if report["eval_errors"]["count"]:
        print(
            f"EVAL ERRORS: {report['eval_errors']['count']} case(s); "
            "these are excluded from metric denominators."
        )
        for error in report["eval_errors"]["cases"]:
            print(f"  {error['case_id']}: {error['reason']}")
    if report["abort_reason"]:
        print(f"EVALUATION ABORTED: {report['abort_reason']}")
    if report["metrics"] is None:
        print("Metrics were not finalized.")
    else:
        for metric, values in report["metrics"].items():
            if metric == "system_errors":
                print(f"System errors: {values['count']}")
                continue
            rate = values["rate"]
            formatted_rate = "n/a" if rate is None else f"{rate:.1%}"
            print(f"{metric}: {values['correct']}/{values['total']} ({formatted_rate})")
    print(f"Result: {result_path}")
    print(f"Isolated trace: {report['trace_file']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the deterministic receipt eval set.")
    parser.add_argument("--label", required=True, help="Short label for the result file")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume an incomplete run with the same label and case selection",
    )
    parser.add_argument(
        "--case-id",
        action="append",
        dest="case_ids",
        help="Run only this golden case; may be supplied more than once",
    )
    parser.add_argument(
        "--trace-file",
        type=Path,
        help="Use a new per-run trace path instead of a unique OS-temp path",
    )
    parser.add_argument(
        "--golden-file",
        type=Path,
        default=DEFAULT_GOLDEN_FILE,
    )
    parser.add_argument(
        "--progress-file",
        type=Path,
        default=DEFAULT_PROGRESS_FILE,
    )
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=DEFAULT_RESULTS_DIR,
    )
    args = parser.parse_args(argv)

    try:
        cases = _select_cases(load_golden_cases(args.golden_file), args.case_ids)
        known_ids = load_known_receipt_ids(args.progress_file)
        golden_sha256 = hashlib.sha256(args.golden_file.read_bytes()).hexdigest()
        report, result_path = run_evaluation(
            cases,
            label=args.label,
            known_receipt_ids=known_ids,
            golden_sha256=golden_sha256,
            results_dir=args.results_dir,
            trace_path=args.trace_file,
            resume=args.resume,
        )
    except ServiceUnavailableError as error:
        print(f"SERVICE CHECK FAILED: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(
            "EVALUATION INTERRUPTED: completed cases are checkpointed. "
            f"Resume with --label {args.label} --resume and the same case selection.",
            file=sys.stderr,
        )
        return 130
    except (OSError, ValueError) as error:
        print(f"EVALUATION SETUP FAILED: {error}", file=sys.stderr)
        return 2

    _print_report(report, result_path)
    if report["status"] == "aborted" or report["eval_errors"]["count"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
