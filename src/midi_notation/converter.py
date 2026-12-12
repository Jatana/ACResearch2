"""End-to-end MIDI-to-canonical-JSON conversion."""
from __future__ import annotations

from pathlib import Path

from .config import load_config
from .midi_events import MidiEvent, pair_notes, read_midi
from .quantization import build_bars, preserve_unquantized, quantize_notes
from .segmentation import segment_document


def convert_events(
    ppq: int,
    events: list[MidiEvent],
    config_path: str | Path | None = None,
) -> dict:
    """Convert already parsed events without reading the MIDI file twice."""
    config = load_config(config_path)
    source_notes, end_tick = pair_notes(events)
    segmentation = segment_document(source_notes, ppq, end_tick, config)
    if segmentation.status == "recognized":
        bars = build_bars(segmentation.segments, segmentation.phases, end_tick, ppq)
        notes = quantize_notes(source_notes, bars, end_tick, ppq)
    else:
        bars = []
        notes = preserve_unquantized(source_notes)
    first = segmentation.segments[0]
    meter = ({"numerator": first["numerator"], "denominator": first["denominator"]} if first["status"] == "recognized" else None)
    return {
        "schemaVersion": "1.0",
        "status": segmentation.status,
        "ppq": ppq,
        "endTick": end_tick,
        "notes": notes,
        "barsTicks": bars,
        "meter": meter,
        "meterConfidence": first["confidence"] if meter else 0,
        "meterSegments": segmentation.segments,
    }


def convert_midi(path: str | Path, config_path: str | Path | None = None) -> dict:
    ppq, events = read_midi(path)
    return convert_events(ppq, events, config_path)
