"""Structural simultaneity checks for the MAESTRO corpus."""
from __future__ import annotations

from collections import Counter
from typing import Iterable

from .midi_events import MidiEvent, SourceNote


def simultaneity_from_events(events: Iterable[MidiEvent]) -> dict[int, int]:
    counts = Counter(
        event.tick
        for event in events
        if event.type == "note_on" and event.note is not None and event.velocity > 0
    )
    return dict(sorted(counts.items()))


def simultaneity_from_source_notes(notes: Iterable[SourceNote]) -> dict[int, int]:
    return dict(sorted(Counter(note.sourceStartTick for note in notes).items()))


def simultaneity_from_document(document: dict) -> dict[int, int]:
    unique: dict[str, int] = {}
    for note in document.get("notes", []):
        source_id = note["sourceNoteId"]
        start = note["sourceStartTick"]
        previous = unique.setdefault(source_id, start)
        if previous != start:
            raise ValueError(f"sourceStartTick changes across segments for {source_id}")
    return dict(sorted(Counter(unique.values()).items()))


def compare_simultaneity(
    events: Iterable[MidiEvent], notes: Iterable[SourceNote], document: dict
) -> dict:
    event_counts = simultaneity_from_events(events)
    canonical_counts = simultaneity_from_source_notes(notes)
    document_counts = simultaneity_from_document(document)
    return {
        "passed": event_counts == canonical_counts == document_counts,
        "events": event_counts,
        "canonical": canonical_counts,
        "document": document_counts,
    }
