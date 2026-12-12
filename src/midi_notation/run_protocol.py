"""Run all protocol-v1 reference cases and produce verifiable artifacts."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
from typing import Any

from .converter import convert_midi
from .lilypond import LilyPondError, compile_pdf, write_score_artifacts
from .validation import ValidationError, validate_document, validate_protocol_summary


CASE_COUNT = 12
AMBIGUOUS_CASE = "ambiguous-short"


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _source_tree_sha256() -> str:
    source_root = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for path in sorted(source_root.glob("*.py")):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _verify_case_hashes(root: Path, case: dict[str, Any]) -> None:
    for path_key, hash_key in (
        ("fixturePath", "fixtureSha256"),
        ("expectedPath", "expectedSha256"),
    ):
        path = root / case[path_key]
        actual = _sha256(path)
        expected = case[hash_key]
        if actual != expected:
            raise ValueError(
                f"{case['id']} {path_key} SHA-256 mismatch: expected {expected}, got {actual}"
            )


def _clear_case_outputs(case_dir: Path) -> None:
    for name in (
        "actual.json",
        "result.json",
        "pdf.json",
        "score.ly",
        "score-inventory.json",
        "score.pdf",
        "stdout.log",
        "stderr.log",
        "run.json",
    ):
        (case_dir / name).unlink(missing_ok=True)


def _failure(case_id: str, check: str, expected: Any, actual: Any, message: str) -> dict[str, Any]:
    return {
        "case": case_id,
        "check": check,
        "expected": expected,
        "actual": actual,
        "message": message,
    }


def _manifest_cases(cases_path: Path) -> tuple[Path, list[dict[str, Any]]]:
    root = cases_path.resolve().parents[2]
    manifest = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = manifest.get("cases")
    if not isinstance(cases, list) or len(cases) != CASE_COUNT:
        raise ValueError(f"protocol v1 requires exactly {CASE_COUNT} cases")
    ids = [case.get("id") for case in cases]
    if any(not isinstance(case_id, str) or not case_id for case_id in ids) or len(set(ids)) != CASE_COUNT:
        raise ValueError("protocol v1 case ids must be twelve unique non-empty strings")
    if any(case.get("required") is not True for case in cases):
        raise ValueError("all protocol v1 cases must be required")
    return root, cases


def run_protocol(
    cases_path: Path,
    artifacts: Path,
    lilypond: str | Path,
    config_path: Path | None = None,
) -> dict[str, Any]:
    """Run the canonical JSON, schema, semantic, and PDF checks."""
    root, cases = _manifest_cases(cases_path)
    artifacts.mkdir(parents=True, exist_ok=True)
    failures: list[dict[str, Any]] = []
    pdf_results: list[dict[str, Any]] = []

    for case in cases:
        case_id = case["id"]
        _verify_case_hashes(root, case)
        case_dir = artifacts / case_id
        case_dir.mkdir(parents=True, exist_ok=True)
        _clear_case_outputs(case_dir)
        input_path = case_dir / "input.mid"
        expected_copy = case_dir / "expected.json"
        actual_path = case_dir / "actual.json"
        shutil.copyfile(root / case["fixturePath"], input_path)
        shutil.copyfile(root / case["expectedPath"], expected_copy)

        result: dict[str, Any] = {
            "case": case_id,
            "passed": False,
            "pdfSkipped": case_id == AMBIGUOUS_CASE,
            "technicalValid": None,
        }
        case_failure: dict[str, Any] | None = None
        expected: Any
        actual: Any = None
        try:
            expected = json.loads(expected_copy.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            expected = None
            case_failure = _failure(
                case_id,
                "expected-json",
                "valid JSON",
                f"{type(exc).__name__}: {exc}",
                "expected.json could not be loaded",
            )

        try:
            actual = convert_midi(input_path, config_path)
        except Exception as exc:  # conversion failures are case results, not runner crashes
            case_failure = case_failure or _failure(
                case_id,
                "conversion",
                "successful conversion",
                f"{type(exc).__name__}: {exc}",
                "MIDI conversion failed",
            )
        _write_json(actual_path, actual)

        if case_failure is None:
            try:
                validate_document(expected)
            except ValidationError as exc:
                case_failure = _failure(
                    case_id,
                    "expected-schema-semantic",
                    "valid canonical document",
                    str(exc),
                    "expected.json failed schema or semantic validation",
                )
        if case_failure is None:
            try:
                validate_document(actual)
            except ValidationError as exc:
                case_failure = _failure(
                    case_id,
                    "actual-schema-semantic",
                    "valid canonical document",
                    str(exc),
                    "actual.json failed schema or semantic validation",
                )
        if case_failure is None and actual != expected:
            case_failure = _failure(
                case_id,
                "canonical-json",
                expected,
                actual,
                "actual.json differs from expected.json",
            )

        if case_failure is None and case_id == AMBIGUOUS_CASE:
            result["technicalValid"] = True
            pdf = {
                "id": case_id,
                "pdfSkipped": True,
                "technicalValid": True,
            }
            _write_json(case_dir / "pdf.json", pdf)
            _write_json(case_dir / "run.json", pdf)
            pdf_results.append(pdf)
        elif case_failure is None:
            try:
                score_path, inventory_path = write_score_artifacts(actual, case_dir, case_id)
                pdf = compile_pdf(score_path, lilypond=lilypond)
                pdf.update(
                    {
                        "id": case_id,
                        "pdfSkipped": False,
                        "scorePath": str(score_path),
                        "inventoryPath": str(inventory_path),
                    }
                )
                _write_json(case_dir / "pdf.json", pdf)
                _write_json(case_dir / "run.json", pdf)
                pdf_results.append(pdf)
                result["technicalValid"] = pdf["technicalValid"]
                if not pdf["technicalValid"]:
                    case_failure = _failure(
                        case_id,
                        "pdf-technical",
                        True,
                        False,
                        "LilyPond did not produce a technically valid PDF",
                    )
            except (LilyPondError, OSError) as exc:
                result["technicalValid"] = False
                case_failure = _failure(
                    case_id,
                    "pdf-generation",
                    "technically valid PDF",
                    f"{type(exc).__name__}: {exc}",
                    "PDF generation failed",
                )

        if case_failure is not None:
            failures.append(case_failure)
        else:
            result["passed"] = True
        _write_json(case_dir / "result.json", result)

    summary = {"N": CASE_COUNT, "passed": CASE_COUNT - len(failures), "failures": failures}
    validate_protocol_summary(summary)
    _write_json(artifacts / "summary.json", summary)
    _write_json(
        artifacts / "pdf-summary.json",
        {
            "expected": CASE_COUNT - 1,
            "generated": sum(not item["pdfSkipped"] for item in pdf_results),
            "passed": sum(
                not item["pdfSkipped"] and item["technicalValid"] for item in pdf_results
            ),
            "skipped": [item["id"] for item in pdf_results if item["pdfSkipped"]],
            "cases": pdf_results,
        },
    )
    _write_json(
        artifacts / "protocol-run.json",
        {
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "runner": "python -m midi_notation.run_protocol",
            "python": platform.python_version(),
            "sourceTreeSha256": _source_tree_sha256(),
            "casesSha256": _sha256(cases_path),
            "configSha256": _sha256(config_path) if config_path is not None else None,
            "summarySha256": _sha256(artifacts / "summary.json"),
            "pdfSummarySha256": _sha256(artifacts / "pdf-summary.json"),
        },
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path("protocol/v1/cases.json"))
    parser.add_argument("--config", type=Path, default=Path("protocol/v1/config.json"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/v1"))
    parser.add_argument("--lilypond", default=os.environ.get("LILYPOND_BIN", "lilypond"))
    args = parser.parse_args(argv)
    try:
        summary = run_protocol(args.cases, args.artifacts, args.lilypond, args.config)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"protocol v1 runner error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["passed"] == summary["N"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
