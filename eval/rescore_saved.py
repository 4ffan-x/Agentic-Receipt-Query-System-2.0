import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from eval.run_eval import (
    DEFAULT_GOLDEN_FILE,
    DEFAULT_PROGRESS_FILE,
    SCORER_VERSION,
    _cited_receipt_ids,
    load_golden_cases,
    load_known_receipt_ids,
    score_case,
    summarize_scores,
)


SCORER_1_1_SHA256 = "0c9664072b934642a4a4ce9e35d3cc5f0cc75d585ca0c4a42c2434659164d7f2"
DEFAULT_FULL_REPORT = Path(__file__).resolve().parent / "results" / "2026-12-21_phase4-full.json"
CASE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def _load_traces(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    traces_by_question: dict[str, dict[str, Any]] = {}
    trace_files = report.get("trace_files")
    if not isinstance(trace_files, list) or not trace_files:
        raise ValueError("Saved eval report has no isolated trace file list")

    for trace_file in trace_files:
        path = Path(trace_file)
        if not path.is_file():
            raise FileNotFoundError(f"Saved isolated trace file not found: {path}")
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                trace = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON in trace {path} at line {line_number}: {error}"
                ) from error
            question = trace.get("question") if isinstance(trace, dict) else None
            if not isinstance(question, str):
                raise ValueError(f"Trace {path} line {line_number} has no question string")
            traces_by_question[question] = trace
    return traces_by_question


def rescore_saved_report(
    report_path: Path,
    *,
    golden_path: Path = DEFAULT_GOLDEN_FILE,
    progress_path: Path = DEFAULT_PROGRESS_FILE,
    output_path: Path | None = None,
) -> dict[str, Any]:
    saved_report = json.loads(report_path.read_text(encoding="utf-8"))
    if saved_report.get("status") != "completed":
        raise ValueError("Only a completed saved eval report can be rescored")
    if saved_report.get("scorer_version") != "1.1":
        raise ValueError("Input report must have been scored with frozen scorer 1.1")
    if saved_report.get("scorer_sha256") != SCORER_1_1_SHA256:
        raise ValueError("Input report scorer hash does not match the frozen scorer 1.1")

    golden_bytes = golden_path.read_bytes()
    golden_sha256 = hashlib.sha256(golden_bytes).hexdigest()
    if saved_report.get("golden_sha256") != golden_sha256:
        raise ValueError("Golden set hash differs from the saved eval report")

    cases = load_golden_cases(golden_path)
    case_ids = [case["id"] for case in cases]
    if saved_report.get("case_ids") != case_ids:
        raise ValueError("Saved report case selection/order differs from the golden set")
    saved_case_results = saved_report.get("cases")
    if not isinstance(saved_case_results, list) or [
        result.get("case_id") for result in saved_case_results
    ] != case_ids:
        raise ValueError("Saved report case results are missing or out of order")

    traces = _load_traces(saved_report)
    known_receipt_ids = load_known_receipt_ids(progress_path)
    rescored = []
    flips = []
    for case, old_result in zip(cases, saved_case_results):
        trace = traces.get(case["question"])
        if trace is None:
            raise ValueError(f"No saved trace found for case {case['id']}")
        score = score_case(case, trace, known_receipt_ids)
        if score.answer_correct and not old_result.get("answer_correct", False):
            flip = {
                "case_id": case["id"],
                "question": case["question"],
                "answer": trace["answer"],
                "cited_receipt_ids": sorted(_cited_receipt_ids(trace["answer"])),
            }
            flips.append(flip)
        rescored.append(score)

    metrics_1_2 = summarize_scores(rescored)
    summary = {
        "created_at": saved_report.get("created_at"),
        "rescore_created_at": datetime.now(timezone.utc).isoformat(),
        "label": saved_report.get("label"),
        "source_report": str(report_path.resolve()),
        "source_scorer_version": "1.1",
        "source_scorer_sha256": saved_report["scorer_sha256"],
        "scorer_version": SCORER_VERSION,
        "scorer_sha256": hashlib.sha256(
            Path(__file__).with_name("run_eval.py").read_bytes()
        ).hexdigest(),
        "golden_sha256": golden_sha256,
        "model_rerun": False,
        "metrics_1_1": saved_report["metrics"],
        "metrics_1_2": metrics_1_2,
        "answer_fail_to_pass_count": len(flips),
        "answer_fail_to_pass_cases": flips,
        "flips_above_expected_eight": len(flips) > 8,
    }

    if output_path is None:
        output_path = report_path.with_name(
            f"{report_path.stem}-rescored-v1.2.json"
        )
    if output_path.exists():
        raise FileExistsError(f"Rescore output already exists: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    summary["output_path"] = str(output_path.resolve())
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rescore a completed saved eval report without rerunning the model."
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_FULL_REPORT)
    parser.add_argument("--golden-file", type=Path, default=DEFAULT_GOLDEN_FILE)
    parser.add_argument("--progress-file", type=Path, default=DEFAULT_PROGRESS_FILE)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    summary = rescore_saved_report(
        args.report,
        golden_path=args.golden_file,
        progress_path=args.progress_file,
        output_path=args.output,
    )
    print(json.dumps({
        "output_path": summary["output_path"],
        "metrics_1_1": summary["metrics_1_1"],
        "metrics_1_2": summary["metrics_1_2"],
        "answer_fail_to_pass_count": summary["answer_fail_to_pass_count"],
        "flips_above_expected_eight": summary["flips_above_expected_eight"],
        "answer_fail_to_pass_cases": summary["answer_fail_to_pass_cases"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
