"""Evaluate protocol-v1 beat, downbeat, and meter predictions on ASAP v1.2."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
from typing import Any

from .asap import (
    build_tempo_map,
    matching_metrics,
    meter_accuracy_counts,
    partition_predictions,
    predicted_beats,
    reference_meter_segments,
    times_to_ticks,
)
from .converter import convert_events
from .midi_events import MidiDiagnosticError, read_midi
from .runtime import ConversionTimeoutError, conversion_time_limit, write_json
from .validation import ValidationError, validate_document


def _metric_accumulator() -> dict[str, Any]:
    return {"TP": 0, "FP": 0, "FN": 0, "errors": []}


def _merge_metric(accumulator: dict[str, Any], metric: dict, errors: list[int]) -> None:
    for key in ("TP", "FP", "FN"):
        accumulator[key] += metric[key]
    accumulator["errors"].extend(errors)


def _finalize_metric(accumulator: dict[str, Any]) -> dict[str, Any]:
    true_positive = accumulator["TP"]
    false_positive = accumulator["FP"]
    false_negative = accumulator["FN"]
    errors = sorted(accumulator["errors"])
    precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0
    recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
    p95_index = __import__("math").ceil(0.95 * len(errors)) - 1 if errors else None
    return {
        "TP": true_positive,
        "FP": false_positive,
        "FN": false_negative,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "meanAbsoluteErrorTicks": sum(errors) / len(errors) if errors else None,
        "p95AbsoluteErrorTicks": errors[p95_index] if p95_index is not None else None,
    }


def _type_for_time(type_by_time: dict[float, str], value: float, default: str) -> str:
    return type_by_time.get(float(value), default)


def _reset_item_dir(item_dir: Path) -> None:
    if item_dir.exists():
        shutil.rmtree(item_dir)
    item_dir.mkdir(parents=True)


def evaluate_document(
    document: dict | None,
    ppq: int,
    events,
    annotation: dict,
) -> tuple[dict[str, Any], dict[str, dict[str, list[int]]]]:
    tempo_map = build_tempo_map(events, ppq)
    type_by_time = {float(value): kind for value, kind in annotation["performance_beats_type"].items()}
    beat_times = annotation["performance_beats"]
    downbeat_times = annotation["performance_downbeats"]
    regular_beat_times = [value for value in beat_times if _type_for_time(type_by_time, value, "b") != "bR"]
    br_beat_times = [value for value in beat_times if _type_for_time(type_by_time, value, "b") == "bR"]
    regular_downbeat_times = [
        value for value in downbeat_times if _type_for_time(type_by_time, value, "db") != "bR"
    ]
    br_downbeat_times = [
        value for value in downbeat_times if _type_for_time(type_by_time, value, "db") == "bR"
    ]

    regular_beats = times_to_ticks(regular_beat_times, ppq, tempo_map)
    br_beats = times_to_ticks(br_beat_times, ppq, tempo_map)
    regular_downbeats = times_to_ticks(regular_downbeat_times, ppq, tempo_map)
    br_downbeats = times_to_ticks(br_downbeat_times, ppq, tempo_map)
    predicted_beat_ticks, predicted_downbeat_ticks = predicted_beats(document or {})
    tolerance = ppq // 8
    regular_predictions, br_predictions = partition_predictions(
        predicted_beat_ticks, br_beats, tolerance
    )
    regular_downbeat_predictions, br_downbeat_predictions = partition_predictions(
        predicted_downbeat_ticks, br_downbeats, tolerance
    )

    regular_beat_metric, regular_beat_errors = matching_metrics(
        regular_predictions, regular_beats, tolerance
    )
    regular_downbeat_metric, regular_downbeat_errors = matching_metrics(
        regular_downbeat_predictions, regular_downbeats, tolerance
    )
    br_beat_metric, br_beat_errors = matching_metrics(br_predictions, br_beats, tolerance)
    br_downbeat_metric, br_downbeat_errors = matching_metrics(
        br_downbeat_predictions, br_downbeats, tolerance
    )

    reference_segments = reference_meter_segments(
        annotation["perf_time_signatures"], ppq, tempo_map
    )
    regular_meter_correct, regular_meter_total = meter_accuracy_counts(
        document, regular_beats, reference_segments
    )
    br_meter_correct, br_meter_total = meter_accuracy_counts(document, br_beats, reference_segments)
    result = {
        "regular": {
            "meterCorrect": regular_meter_correct,
            "meterTotal": regular_meter_total,
            "meterAccuracy": regular_meter_correct / regular_meter_total if regular_meter_total else None,
            "beats": regular_beat_metric,
            "downbeats": regular_downbeat_metric,
        },
        "bR": {
            "meterCorrect": br_meter_correct,
            "meterTotal": br_meter_total,
            "meterAccuracy": br_meter_correct / br_meter_total if br_meter_total else None,
            "beats": br_beat_metric,
            "downbeats": br_downbeat_metric,
        },
    }
    errors = {
        "regular": {"beats": regular_beat_errors, "downbeats": regular_downbeat_errors},
        "bR": {"beats": br_beat_errors, "downbeats": br_downbeat_errors},
    }
    return result, errors


def run_asap(
    config_path: Path,
    manifest_path: Path,
    artifacts: Path,
    per_file_timeout: float | None,
) -> dict[str, Any]:
    root = manifest_path.resolve().parents[1]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    data_root = root / manifest["preparedDataRoot"]
    entries = [
        entry
        for entry in manifest["entries"]
        if entry["source"] == "ASAP" and entry["version"] == "1.2"
    ]
    if len(entries) != 1067:
        raise ValueError(f"ASAP v1.2 evaluation requires 1067 entries, got {len(entries)}")
    annotation_path = data_root / manifest["sources"]["ASAP"]["annotationIndex"]["path"]
    annotations = json.loads(annotation_path.read_text(encoding="utf-8"))

    aggregate = {
        group: {
            "meterCorrect": 0,
            "meterTotal": 0,
            "beats": _metric_accumulator(),
            "downbeats": _metric_accumulator(),
        }
        for group in ("regular", "bR")
    }
    outcomes = {"recognized": 0, "partial": 0, "ambiguous": 0, "failed": 0}

    for entry in entries:
        item_dir = artifacts / "asap" / entry["id"]
        _reset_item_dir(item_dir)
        midi_path = data_root / entry["midi"]["path"]
        annotation = annotations[entry["annotations"]["performance_beats"]["record"]]
        document = None
        ppq = None
        events = []
        diagnostic = None
        outcome = "failed"
        try:
            ppq, events = read_midi(midi_path)
            with conversion_time_limit(per_file_timeout):
                document = convert_events(ppq, events, config_path)
            validate_document(document)
            outcome = document["status"]
            write_json(item_dir / "actual.json", document)
        except ConversionTimeoutError as exc:
            diagnostic = {"code": "conversion_timeout", "message": str(exc), "stage": "conversion"}
        except (MidiDiagnosticError, ValidationError, OSError, ValueError) as exc:
            diagnostic = {
                "code": getattr(exc, "code", type(exc).__name__),
                "message": str(exc),
                "stage": "conversion",
            }

        if ppq is None:
            # All official files are expected to parse; retain attempt diagnostics if one does not.
            evaluation = {
                group: {
                    "meterCorrect": 0,
                    "meterTotal": 0,
                    "meterAccuracy": None,
                    "beats": {"TP": 0, "FP": 0, "FN": 0, "precision": 0, "recall": 0, "f1": 0, "meanAbsoluteErrorTicks": None, "p95AbsoluteErrorTicks": None},
                    "downbeats": {"TP": 0, "FP": 0, "FN": 0, "precision": 0, "recall": 0, "f1": 0, "meanAbsoluteErrorTicks": None, "p95AbsoluteErrorTicks": None},
                }
                for group in ("regular", "bR")
            }
            errors = {group: {"beats": [], "downbeats": []} for group in ("regular", "bR")}
        else:
            evaluation, errors = evaluate_document(document, ppq, events, annotation)

        outcomes[outcome] += 1
        for group in ("regular", "bR"):
            aggregate[group]["meterCorrect"] += evaluation[group]["meterCorrect"]
            aggregate[group]["meterTotal"] += evaluation[group]["meterTotal"]
            for kind in ("beats", "downbeats"):
                _merge_metric(aggregate[group][kind], evaluation[group][kind], errors[group][kind])
        write_json(
            item_dir / "run.json",
            {
                "id": entry["id"],
                "outcome": outcome,
                "exitCode": 0 if outcome != "failed" else 1,
                "diagnostic": diagnostic,
                "metrics": evaluation,
            },
        )

    summary: dict[str, Any] = {
        "source": "ASAP",
        "version": "1.2",
        "attempted": len(entries),
        "perFileTimeoutSeconds": per_file_timeout,
        "outcomes": outcomes,
    }
    for group in ("regular", "bR"):
        meter_total = aggregate[group]["meterTotal"]
        summary[group] = {
            "meterCorrect": aggregate[group]["meterCorrect"],
            "meterTotal": meter_total,
            "meterAccuracy": aggregate[group]["meterCorrect"] / meter_total if meter_total else None,
            "beats": _finalize_metric(aggregate[group]["beats"]),
            "downbeats": _finalize_metric(aggregate[group]["downbeats"]),
        }
    write_json(artifacts / "asap-summary.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("protocol/v1/config.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.json"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/v1"))
    parser.add_argument("--per-file-timeout", type=float, default=1.0)
    args = parser.parse_args(argv)
    summary = run_asap(args.config, args.manifest, args.artifacts, args.per_file_timeout)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["outcomes"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
