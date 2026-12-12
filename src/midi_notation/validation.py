"""JSON Schema and cross-field semantic validation."""
from __future__ import annotations

from collections import defaultdict
import json
import math
from pathlib import Path
from typing import Any

from .config import load_config
from .meter import METER_ORDER, bar_ticks


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "schema" / "midi-notation-v1.schema.json"
SUMMARY_SCHEMA_PATH = ROOT / "schema" / "protocol-summary-v1.schema.json"


class ValidationError(ValueError):
    pass


def _fail(message: str) -> None:
    raise ValidationError(message)


def _strictly_increasing(values: list[int]) -> bool:
    return all(left < right for left, right in zip(values, values[1:]))


def validate_document(document: dict[str, Any], schema_path: str | Path | None = None) -> None:
    try:
        import jsonschema
    except ImportError as exc:  # pragma: no cover
        raise ValidationError("jsonschema is required") from exc
    path = Path(schema_path) if schema_path else SCHEMA_PATH
    with path.open(encoding="utf-8") as stream:
        schema = json.load(stream)
    try:
        jsonschema.Draft202012Validator(schema).validate(document)
    except jsonschema.ValidationError as exc:
        location = ".".join(str(part) for part in exc.absolute_path)
        raise ValidationError(f"schema:{location}: {exc.message}") from exc

    allowed_meters = set(METER_ORDER)
    minimums = load_config()["minimums"]
    meter = document["meter"]
    if meter is not None and (meter["numerator"], meter["denominator"]) not in allowed_meters:
        _fail("meter is not one of the six protocol meters")
    bars = document["barsTicks"]
    if not _strictly_increasing(bars):
        _fail("barsTicks must be strictly increasing")
    if any(tick >= document["endTick"] for tick in bars):
        _fail("barsTicks must be smaller than endTick")
    if "breaks" in document and not _strictly_increasing(document["breaks"]):
        _fail("breaks must be strictly increasing")
    if "barOffsets" in document and len(document["barOffsets"]) != len(bars):
        _fail("barOffsets length must equal barsTicks length")
    if "barOffsets" in document and not all(math.isfinite(value) for value in document["barOffsets"]):
        _fail("barOffsets values must be finite")
    if "barShifted" in document and len(document["barShifted"]) != len(bars):
        _fail("barShifted length must equal barsTicks length")

    segments = document["meterSegments"]
    starts = [segment["startTick"] for segment in segments]
    if starts[0] != 0 or not _strictly_increasing(starts):
        _fail("meterSegments must start at 0 and be strictly ordered")
    if any(start >= document["endTick"] for start in starts[1:]):
        _fail("meter segment starts must be smaller than endTick")
    for note in document["notes"]:
        if note["sourceEndTick"] <= note["sourceStartTick"]:
            _fail("sourceEndTick must be greater than sourceStartTick")
    source_onsets = sorted({note["sourceStartTick"] for note in document["notes"]})
    expected_end_tick = max(
        (note["sourceEndTick"] for note in document["notes"]),
        default=0,
    )
    if document["endTick"] != expected_end_tick:
        _fail("endTick must equal the maximum sourceEndTick")
    for index, segment in enumerate(segments):
        segment_end = (
            segments[index + 1]["startTick"]
            if index + 1 < len(segments)
            else document["endTick"]
        )
        segment_onsets = {
            onset
            for onset in source_onsets
            if segment["startTick"] <= onset < segment_end
        }
        if document["endTick"] > 0 and not segment_onsets:
            _fail("every nonempty meter segment must contain a note onset")
        if segment["status"] == "recognized":
            if (segment["numerator"], segment["denominator"]) not in allowed_meters:
                _fail("recognized segment meter is not allowed")
        else:
            candidate_pairs = [(item["numerator"], item["denominator"]) for item in segment["candidates"]]
            rejected_pairs = [(item["numerator"], item["denominator"]) for item in segment["rejectedCandidates"]]
            if candidate_pairs != [meter for meter in METER_ORDER if meter in candidate_pairs]:
                _fail("candidates are not in fixed meter order")
            if rejected_pairs != [meter for meter in METER_ORDER if meter in rejected_pairs]:
                _fail("rejectedCandidates are not in fixed meter order")
            if set(candidate_pairs) & set(rejected_pairs):
                _fail("a meter cannot be both candidate and rejected")
            if set(candidate_pairs) | set(rejected_pairs) != allowed_meters:
                _fail("ambiguous segment must account for all six meters")
            for item in segment["candidates"]:
                if item["uniqueOnsets"] != len(segment_onsets):
                    _fail("candidate uniqueOnsets does not match the segment")
                length = bar_ticks(
                    document["ppq"],
                    item["numerator"],
                    item["denominator"],
                )
                phase = item["phaseTick"]
                if index == 0:
                    admissible_phases = {
                        segment["startTick"],
                        *(
                            onset
                            for onset in segment_onsets
                            if segment["startTick"] < onset < min(
                                segment_end,
                                segment["startTick"] + length,
                            )
                        ),
                    }
                    if phase not in admissible_phases:
                        _fail("candidate phaseTick is not admissible")
                elif phase != segment["startTick"]:
                    _fail("noninitial candidate phaseTick must equal startTick")
                expected_full_bars = max(0, (segment_end - phase) // length)
                if item["fullBars"] != expected_full_bars:
                    _fail("candidate fullBars does not match phase and segment end")
                expected = (item["onsetError"] + item["accentError"]) / 2
                if abs(expected - item["totalError"]) > 1e-12:
                    _fail("candidate totalError does not match the configured weights")
            for item in segment["rejectedCandidates"]:
                if item["uniqueOnsets"] != len(segment_onsets):
                    _fail("rejected candidate uniqueOnsets does not match the segment")
                length = bar_ticks(
                    document["ppq"],
                    item["numerator"],
                    item["denominator"],
                )
                phases = [segment["startTick"]]
                if index == 0:
                    phases.extend(
                        onset
                        for onset in segment_onsets
                        if segment["startTick"] < onset < min(
                            segment_end,
                            segment["startTick"] + length,
                        )
                    )
                expected_full_bars = max(
                    max(0, (segment_end - phase) // length)
                    for phase in phases
                )
                if item["fullBars"] != expected_full_bars:
                    _fail("rejected candidate fullBars is not the phase maximum")
                expected_reason = (
                    "insufficient_onsets"
                    if len(segment_onsets) < minimums["uniqueOnsets"]
                    else "insufficient_full_bars"
                    if expected_full_bars < minimums["fullBars"]
                    else None
                )
                if expected_reason is None:
                    _fail("rejected candidate satisfies protocol minimums")
                if item["reason"] != expected_reason:
                    _fail("rejected candidate reason does not match protocol minimums")

    recognized_count = sum(segment["status"] == "recognized" for segment in segments)
    expected_status = "recognized" if recognized_count == len(segments) else ("partial" if recognized_count else "ambiguous")
    if document["status"] != expected_status:
        _fail("document status does not match meterSegments")
    first = segments[0]
    if first["status"] == "recognized":
        expected_meter = {"numerator": first["numerator"], "denominator": first["denominator"]}
        if meter != expected_meter or document["meterConfidence"] != first["confidence"]:
            _fail("top-level meter fields must mirror the first segment")
    elif meter is not None or document["meterConfidence"] != 0:
        _fail("an ambiguous first segment requires null meter and zero confidence")

    if document["status"] == "recognized":
        if document["endTick"] > 0 and (not bars or bars[0] != 0):
            _fail("recognized document barsTicks must begin with 0")
    elif bars:
        _fail("partial and ambiguous documents require barsTicks []")

    grouped: dict[str, list[dict]] = defaultdict(list)
    for note in document["notes"]:
        if note["sourceEndTick"] <= note["sourceStartTick"]:
            _fail("sourceEndTick must be greater than sourceStartTick")
        grouped[note["sourceNoteId"]].append(note)
        if document["status"] != "recognized":
            if note["start"] != note["sourceStartTick"] or note["dur"] != note["sourceEndTick"] - note["sourceStartTick"]:
                _fail("unrecognized documents must preserve source timing")
            if any(note[field] is not None for field in ("quantizedStartTick", "quantizedEndTick", "barIndex", "barOffsetTick")):
                _fail("unrecognized documents require four null quantization fields")
            if note["tieSegment"] != "single":
                _fail("unrecognized documents require single notes")
        else:
            required = ("quantizedStartTick", "quantizedEndTick", "barIndex", "barOffsetTick")
            if any(note[field] is None for field in required):
                _fail("recognized document quantization fields may not be null")
            if note["quantizedEndTick"] <= note["quantizedStartTick"] or note["quantizedEndTick"] > document["endTick"]:
                _fail("invalid quantized note boundary")
            if note["start"] != note["quantizedStartTick"] or note["dur"] != note["quantizedEndTick"] - note["quantizedStartTick"]:
                _fail("start/dur must mirror quantized boundaries")
    for source_id, notes in grouped.items():
        source_bounds = {(item["sourceStartTick"], item["sourceEndTick"]) for item in notes}
        hands = {item["hand"] for item in notes}
        if len(source_bounds) != 1 or len(hands) != 1:
            _fail(f"source note {source_id} does not preserve source bounds and hand")
        roles = [item["tieSegment"] for item in sorted(notes, key=lambda item: item["start"])]
        if len(roles) == 1 and roles != ["single"]:
            _fail("an unsplit note must have role single")
        if len(roles) > 1 and not (roles[0] == "start" and roles[-1] == "end" and all(role == "middle" for role in roles[1:-1])):
            _fail("tie segment role sequence is invalid")


def validate_protocol_summary(summary: dict[str, Any], schema_path: str | Path | None = None) -> None:
    """Validate the machine-readable result of one complete protocol-v1 run."""
    try:
        import jsonschema
    except ImportError as exc:  # pragma: no cover
        raise ValidationError("jsonschema is required") from exc
    path = Path(schema_path) if schema_path else SUMMARY_SCHEMA_PATH
    with path.open(encoding="utf-8") as stream:
        schema = json.load(stream)
    try:
        jsonschema.Draft202012Validator(schema).validate(summary)
    except jsonschema.ValidationError as exc:
        location = ".".join(str(part) for part in exc.absolute_path)
        raise ValidationError(f"summary-schema:{location}: {exc.message}") from exc
