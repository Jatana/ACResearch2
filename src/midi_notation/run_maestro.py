"""Run the protocol-v1 structural stability check on MAESTRO v3.0.0 test MIDI."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
from typing import Any

from .converter import convert_events
from .lilypond import LilyPondError, compile_pdf, write_score_artifacts
from .maestro import compare_simultaneity
from .midi_events import MidiDiagnosticError, pair_notes, read_midi
from .runtime import ConversionTimeoutError, conversion_time_limit, write_json
from .validation import ValidationError, validate_document


def _diagnostic(error: Exception, stage: str) -> dict[str, str]:
    code = "conversion_timeout" if isinstance(error, ConversionTimeoutError) else getattr(
        error, "code", type(error).__name__
    )
    return {
        "code": code,
        "message": str(error),
        "stage": stage,
    }


def run_maestro(
    config_path: Path,
    manifest_path: Path,
    artifacts: Path,
    lilypond: str | Path,
    per_file_timeout: float | None,
) -> dict[str, Any]:
    root = manifest_path.resolve().parents[1]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    data_root = root / manifest["preparedDataRoot"]
    entries = [
        entry
        for entry in manifest["entries"]
        if entry["source"] == "MAESTRO"
        and entry["version"] == "3.0.0"
        and entry["split"] == "test"
    ]
    if len(entries) != 177:
        raise ValueError(f"MAESTRO v3.0.0 evaluation requires 177 entries, got {len(entries)}")

    counts = {"recognized": 0, "partial": 0, "ambiguous": 0, "failed": 0}
    for entry in entries:
        item_dir = artifacts / "maestro" / entry["id"]
        if item_dir.exists():
            shutil.rmtree(item_dir)
        item_dir.mkdir(parents=True)
        midi_path = data_root / entry["midi"]["path"]
        document = None
        outcome = "failed"
        diagnostic = None
        checks = {"schemaSemantic": False, "simultaneity": False, "pdf": None}
        try:
            ppq, events = read_midi(midi_path)
            source_notes, _ = pair_notes(events)
            with conversion_time_limit(per_file_timeout):
                document = convert_events(ppq, events, config_path)
            validate_document(document)
            checks["schemaSemantic"] = True
            simultaneity = compare_simultaneity(events, source_notes, document)
            write_json(item_dir / "simultaneity.json", simultaneity)
            if not simultaneity["passed"]:
                raise ValueError("simultaneity maps differ")
            checks["simultaneity"] = True
            write_json(item_dir / "actual.json", document)

            if document["status"] == "recognized":
                score_path, inventory_path = write_score_artifacts(
                    document, item_dir, entry["id"]
                )
                pdf = compile_pdf(score_path, lilypond=lilypond)
                pdf["inventoryPath"] = str(inventory_path)
                write_json(item_dir / "pdf.json", pdf)
                checks["pdf"] = pdf["technicalValid"]
                if not pdf["technicalValid"]:
                    raise LilyPondError("LilyPond output is not technically valid")
            else:
                checks["pdf"] = True
            outcome = document["status"]
        except ConversionTimeoutError as exc:
            diagnostic = _diagnostic(exc, "conversion")
        except MidiDiagnosticError as exc:
            diagnostic = _diagnostic(exc, "midi")
        except ValidationError as exc:
            diagnostic = _diagnostic(exc, "validation")
        except LilyPondError as exc:
            diagnostic = _diagnostic(exc, "pdf")
        except (OSError, ValueError) as exc:
            diagnostic = _diagnostic(exc, "structural")

        counts[outcome] += 1
        run = {
            "id": entry["id"],
            "outcome": outcome,
            "exitCode": 0 if outcome != "failed" else 1,
            "documentStatus": document.get("status") if document else None,
            "checks": checks,
            "diagnostic": diagnostic,
        }
        write_json(item_dir / "run.json", run)

    successful = counts["recognized"] + counts["partial"] + counts["ambiguous"]
    summary = {
        "source": "MAESTRO",
        "version": "3.0.0",
        "attempted": len(entries),
        "perFileTimeoutSeconds": per_file_timeout,
        "successful": successful,
        "recognized": counts["recognized"],
        "partial": counts["partial"],
        "ambiguous": counts["ambiguous"],
        "failed": counts["failed"],
        "rates": {
            key: value / len(entries)
            for key, value in {
                "successful": successful,
                "recognized": counts["recognized"],
                "partial": counts["partial"],
                "ambiguous": counts["ambiguous"],
                "failed": counts["failed"],
            }.items()
        },
    }
    write_json(artifacts / "maestro-summary.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("protocol/v1/config.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.json"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/v1"))
    parser.add_argument("--lilypond", default=os.environ.get("LILYPOND_BIN", "lilypond"))
    parser.add_argument("--per-file-timeout", type=float, default=1.0)
    args = parser.parse_args(argv)
    summary = run_maestro(
        args.config,
        args.manifest,
        args.artifacts,
        args.lilypond,
        args.per_file_timeout,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
