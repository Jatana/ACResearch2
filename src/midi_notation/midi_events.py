"""MIDI event normalization and deterministic FIFO note pairing."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


class MidiDiagnosticError(ValueError):
    """A deterministic input rejection with a machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class MidiEvent:
    tick: int
    track: int
    order: int
    type: str
    channel: int = 0
    note: int | None = None
    velocity: int = 0
    control: int | None = None
    value: int | None = None
    tempo: int | None = None
    numerator: int | None = None
    denominator: int | None = None


@dataclass(frozen=True, slots=True)
class SourceNote:
    sourceStartTick: int
    sourceEndTick: int
    pitch: int
    velocity: int
    track: int
    order: int
    channel: int
    sourceNoteId: str = ""

    @property
    def duration(self) -> int:
        return self.sourceEndTick - self.sourceStartTick


def read_midi(path: str | Path) -> tuple[int, list[MidiEvent]]:
    try:
        import mido
    except ImportError as exc:  # pragma: no cover - environment failure
        raise MidiDiagnosticError("missing_dependency", "mido is required") from exc

    midi = mido.MidiFile(str(path))
    if midi.type not in (0, 1):
        raise MidiDiagnosticError("unsupported_midi_type", f"MIDI type {midi.type}")
    ppq = midi.ticks_per_beat
    if not isinstance(ppq, int) or ppq <= 0:
        raise MidiDiagnosticError("smpte_division", "Only positive PPQ division is supported")
    if ppq % 12:
        raise MidiDiagnosticError("invalid_ppq", "PPQ must be divisible by 12")

    events: list[MidiEvent] = []
    for track_index, track in enumerate(midi.tracks):
        absolute_tick = 0
        for order, message in enumerate(track):
            absolute_tick += message.time
            values = {
                "tick": absolute_tick,
                "track": track_index,
                "order": order,
                "type": message.type,
                "channel": getattr(message, "channel", 0),
                "note": getattr(message, "note", None),
                "velocity": getattr(message, "velocity", 0),
                "control": getattr(message, "control", None),
                "value": getattr(message, "value", None),
                "tempo": getattr(message, "tempo", None),
                "numerator": getattr(message, "numerator", None),
                "denominator": getattr(message, "denominator", None),
            }
            events.append(MidiEvent(**values))
    return ppq, sorted(events, key=lambda event: (event.tick, event.track, event.order))


def pair_notes(events: Iterable[MidiEvent]) -> tuple[list[SourceNote], int]:
    pending: dict[tuple[int, int, int], deque[MidiEvent]] = defaultdict(deque)
    notes: list[SourceNote] = []
    for event in sorted(events, key=lambda item: (item.tick, item.track, item.order)):
        if event.note is None:
            continue
        key = (event.track, event.channel, event.note)
        is_on = event.type == "note_on" and event.velocity > 0
        is_off = event.type == "note_off" or (
            event.type == "note_on" and event.velocity == 0
        )
        if is_on:
            pending[key].append(event)
        elif is_off:
            if not pending[key]:
                raise MidiDiagnosticError(
                    "unmatched_note_off",
                    f"Unmatched note ending at tick {event.tick} for {key}",
                )
            start = pending[key].popleft()
            if event.tick <= start.tick:
                raise MidiDiagnosticError("nonpositive_note", "Note duration must be positive")
            notes.append(
                SourceNote(
                    sourceStartTick=start.tick,
                    sourceEndTick=event.tick,
                    pitch=event.note,
                    velocity=start.velocity,
                    track=start.track,
                    order=start.order,
                    channel=start.channel,
                )
            )
    unclosed = [event for queue in pending.values() for event in queue]
    if unclosed:
        first = min(unclosed, key=lambda event: (event.tick, event.track, event.order))
        raise MidiDiagnosticError(
            "unclosed_note_on", f"Unclosed note beginning at tick {first.tick}"
        )

    ordered = sorted(
        notes,
        key=lambda note: (
            note.sourceStartTick,
            note.track,
            note.order,
            note.channel,
            note.pitch,
        ),
    )
    numbered = [
        SourceNote(
            sourceStartTick=note.sourceStartTick,
            sourceEndTick=note.sourceEndTick,
            pitch=note.pitch,
            velocity=note.velocity,
            track=note.track,
            order=note.order,
            channel=note.channel,
            sourceNoteId=f"n-{index:06d}",
        )
        for index, note in enumerate(ordered, 1)
    ]
    end_tick = max((note.sourceEndTick for note in numbered), default=0)
    return numbered, end_tick
