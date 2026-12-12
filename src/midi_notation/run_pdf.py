"""Create LilyPond and PDF artifacts for the recognized protocol cases."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .lilypond import compile_pdf, write_score_artifacts


def run_cases(cases_path: Path, artifacts: Path, lilypond: str) -> list[dict]:
    root = cases_path.resolve().parents[2]
    manifest = json.loads(cases_path.read_text(encoding="utf-8"))
    results = []
    for case in manifest["cases"]:
        case_dir = artifacts / case["id"]
        case_dir.mkdir(parents=True, exist_ok=True)
        document = json.loads((root / case["expectedPath"]).read_text(encoding="utf-8"))
        if document["status"] != "recognized":
            result = {"id": case["id"], "pdfSkipped": True, "technicalValid": True}
            (case_dir / "run.json").write_text(
                json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            results.append(result)
            continue
        score_path, inventory_path = write_score_artifacts(document, case_dir, case["id"])
        result = compile_pdf(score_path, lilypond=lilypond)
        result.update({"id": case["id"], "pdfSkipped": False, "inventoryPath": str(inventory_path)})
        (case_dir / "run.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        results.append(result)
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=Path("protocol/v1/cases.json"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/v1"))
    parser.add_argument("--lilypond", default="lilypond")
    args = parser.parse_args()
    results = run_cases(args.cases, args.artifacts, args.lilypond)
    summary = {
        "expected": 11,
        "generated": sum(not item["pdfSkipped"] for item in results),
        "passed": sum(not item["pdfSkipped"] and item["technicalValid"] for item in results),
        "skipped": [item["id"] for item in results if item["pdfSkipped"]],
        "cases": results,
    }
    args.artifacts.mkdir(parents=True, exist_ok=True)
    (args.artifacts / "pdf-summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["generated"] == 11 and summary["passed"] == 11 else 1


if __name__ == "__main__":
    raise SystemExit(main())
