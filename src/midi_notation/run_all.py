"""Run the protocol-v1 reference, ASAP, and MAESTRO evaluations in sequence."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .run_asap import run_asap
from .run_maestro import run_maestro
from .run_protocol import run_protocol
from .runtime import write_json


def run_all(
    config_path: Path,
    cases_path: Path,
    manifest_path: Path,
    artifacts: Path,
    lilypond: str | Path,
    per_file_timeout: float | None,
) -> tuple[dict, int]:
    protocol = run_protocol(cases_path, artifacts, lilypond, config_path)
    asap = run_asap(config_path, manifest_path, artifacts, per_file_timeout)
    maestro = run_maestro(
        config_path,
        manifest_path,
        artifacts,
        lilypond,
        per_file_timeout,
    )
    summary_paths = [
        artifacts / "summary.json",
        artifacts / "asap-summary.json",
        artifacts / "maestro-summary.json",
    ]
    result = {
        "protocol": {"N": protocol["N"], "passed": protocol["passed"]},
        "ASAP": {"attempted": asap["attempted"], "outcomes": asap["outcomes"]},
        "MAESTRO": {
            key: maestro[key]
            for key in ("attempted", "successful", "recognized", "partial", "ambiguous", "failed")
        },
        "summaryPaths": [str(path) for path in summary_paths],
    }
    write_json(artifacts / "run-all-summary.json", result)
    passed = (
        protocol["passed"] == protocol["N"]
        and asap["outcomes"]["failed"] == 0
        and maestro["failed"] == 0
    )
    return result, 0 if passed else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("protocol/v1/config.json"))
    parser.add_argument("--cases", type=Path, default=Path("protocol/v1/cases.json"))
    parser.add_argument("--data-manifest", type=Path, default=Path("data/manifest.json"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/v1"))
    parser.add_argument("--lilypond", default=os.environ.get("LILYPOND_BIN", "lilypond"))
    parser.add_argument("--per-file-timeout", type=float, default=1.0)
    args = parser.parse_args(argv)
    result, exit_code = run_all(
        args.config,
        args.cases,
        args.data_manifest,
        args.artifacts,
        args.lilypond,
        args.per_file_timeout,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
