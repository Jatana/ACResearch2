"""Choose a bar grid for PDF export without mutating the source document."""
from __future__ import annotations

import copy
from typing import Any, Iterable

from .meter import METER_ORDER, bar_ticks, score_phase
from .midi_events import MidiEvent, SourceNote, pair_notes
from .quantization import build_bars, quantize_notes


def _recognized_export(document: dict[str, Any]) -> dict[str, Any]:
    exported = copy.deepcopy(document)
    exported["sourceDocumentStatus"] = document["status"]
    exported["exportGrid"] = {
        "source": "recognized-document",
        "preliminary": False,
    }
    return exported


def _supported_time_signatures(
    events: Iterable[MidiEvent],
) -> list[MidiEvent]:
    supported = []
    for event in sorted(events, key=lambda item: (item.tick, item.track, item.order)):
        meter = (event.numerator, event.denominator)
        if event.type == "time_signature" and meter in METER_ORDER:
            supported.append(event)
    return supported


def _first_at_each_tick(events: list[MidiEvent]) -> list[MidiEvent]:
    selected: list[MidiEvent] = []
    seen: set[int] = set()
    for event in events:
        if event.tick not in seen:
            selected.append(event)
            seen.add(event.tick)
    return selected


def _fallback_candidate(
    notes: list[SourceNote], ppq: int, end_tick: int
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    candidates = []
    onsets = sorted({note.sourceStartTick for note in notes})
    for meter_index, (numerator, denominator) in enumerate(METER_ORDER):
        length = bar_ticks(ppq, numerator, denominator)
        phases = [0, *(tick for tick in onsets if 0 < tick < min(end_tick, length))]
        for phase_tick in sorted(set(phases)):
            candidate = score_phase(
                notes,
                ppq,
                0,
                end_tick,
                numerator,
                denominator,
                phase_tick,
            )
            candidates.append(
                {
                    **candidate.public(),
                    "meterOrder": meter_index,
                }
            )
    if not candidates:
        raise ValueError("No export-grid candidate is available")
    selected = min(
        candidates,
        key=lambda item: (
            item["totalError"],
            item["meterOrder"],
            item["phaseTick"],
        ),
    )
    return selected, candidates


def _build_export(
    document: dict[str, Any],
    notes: list[SourceNote],
    segments: list[dict[str, Any]],
    phases: list[int],
    export_grid: dict[str, Any],
) -> dict[str, Any]:
    ppq = int(document["ppq"])
    end_tick = int(document["endTick"])
    bars = build_bars(segments, phases, end_tick, ppq)
    if not bars or bars[0] != 0:
        raise ValueError("Export grid must begin at tick 0")
    exported = copy.deepcopy(document)
    exported.update(
        {
            "status": "recognized",
            "sourceDocumentStatus": document["status"],
            "notes": quantize_notes(notes, bars, end_tick, ppq),
            "barsTicks": bars,
            "meter": {
                "numerator": segments[0]["numerator"],
                "denominator": segments[0]["denominator"],
            },
            "meterConfidence": segments[0]["confidence"],
            "meterSegments": segments,
            "exportGrid": export_grid,
        }
    )
    return exported


def prepare_export_document(
    document: dict[str, Any], events: Iterable[MidiEvent]
) -> dict[str, Any]:
    """Return a recognized export copy while leaving ``document`` untouched.

    Priority is: the document's recognized grid, supported MIDI time-signature
    events beginning at tick zero, then the deterministic minimum-error grid.
    """
    if document.get("status") == "recognized":
        return _recognized_export(document)

    ordered_events = sorted(events, key=lambda item: (item.tick, item.track, item.order))
    notes, end_tick = pair_notes(ordered_events)
    if end_tick != document.get("endTick"):
        raise ValueError("MIDI events and document disagree about endTick")

    supported = _supported_time_signatures(ordered_events)
    if supported and supported[0].tick == 0:
        selected_events = _first_at_each_tick(supported)
        segments = [
            {
                "startTick": event.tick,
                "status": "recognized",
                "numerator": event.numerator,
                "denominator": event.denominator,
                "confidence": 1,
            }
            for event in selected_events
            if event.tick < end_tick
        ]
        if segments:
            return _build_export(
                document,
                notes,
                segments,
                [segment["startTick"] for segment in segments],
                {
                    "source": "midi-time-signature",
                    "preliminary": False,
                    "timeSignatures": [
                        {
                            "tick": segment["startTick"],
                            "numerator": segment["numerator"],
                            "denominator": segment["denominator"],
                        }
                        for segment in segments
                    ],
                },
            )

    selected, candidates = _fallback_candidate(
        notes, int(document["ppq"]), int(document["endTick"])
    )
    segment = {
        "startTick": 0,
        "status": "recognized",
        "numerator": selected["numerator"],
        "denominator": selected["denominator"],
        "confidence": 0,
    }
    public_candidates = [
        {key: value for key, value in candidate.items() if key != "meterOrder"}
        for candidate in candidates
    ]
    return _build_export(
        document,
        notes,
        [segment],
        [selected["phaseTick"]],
        {
            "source": "fallback-minimum-error",
            "preliminary": True,
            "selected": {
                key: value for key, value in selected.items() if key != "meterOrder"
            },
            "candidates": public_candidates,
            "ignoredFirstSupportedTimeSignatureTick": (
                supported[0].tick if supported else None
            ),
        },
    )
