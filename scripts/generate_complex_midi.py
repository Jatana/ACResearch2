#!/usr/bin/env python3
"""Generate the deterministic complex-MIDI control set."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
from typing import Iterable

import mido


PPQ = 480


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def note_track(notes: Iterable[tuple[int, int, int, int]], channel: int) -> mido.MidiTrack:
    events: list[tuple[int, int, mido.Message]] = []
    for order, (start, stop, pitch, velocity) in enumerate(notes):
        events.append(
            (start, order * 2, mido.Message("note_on", channel=channel, note=pitch, velocity=velocity, time=0))
        )
        events.append(
            (stop, order * 2 + 1, mido.Message("note_off", channel=channel, note=pitch, velocity=0, time=0))
        )
    track = mido.MidiTrack()
    previous = 0
    for tick, _, message in sorted(events, key=lambda item: (item[0], item[1])):
        message.time = tick - previous
        previous = tick
        track.append(message)
    track.append(mido.MetaMessage("end_of_track", time=0))
    return track


def conductor(events: Iterable[tuple[int, mido.MetaMessage]]) -> mido.MidiTrack:
    track = mido.MidiTrack()
    previous = 0
    for tick, message in sorted(events, key=lambda item: item[0]):
        message.time = tick - previous
        previous = tick
        track.append(message)
    track.append(mido.MetaMessage("end_of_track", time=0))
    return track


def write_midi(
    path: Path,
    meta_events: list[tuple[int, mido.MetaMessage]],
    notes_by_track: list[list[tuple[int, int, int, int]]],
) -> None:
    midi = mido.MidiFile(type=1, ticks_per_beat=PPQ)
    midi.tracks.append(conductor(meta_events))
    for channel, notes in enumerate(notes_by_track):
        midi.tracks.append(note_track(notes, channel))
    midi.save(path)


def irregular_polyphony(
    *, seed: int, attacks: int, end_tick: int
) -> list[list[tuple[int, int, int, int]]]:
    """Build deterministic, deliberately meter-ambiguous two-track polyphony."""
    rng = random.Random(seed)
    choices = list(range(0, end_tick - 960, 60))
    starts = sorted(rng.sample(choices, attacks))
    notes: list[list[tuple[int, int, int, int]]] = [[], []]
    for track in (0, 1):
        for index, start in enumerate(starts):
            duration = rng.choice((120, 180, 240, 300, 360, 420, 480, 600, 720))
            pitch = 40 + ((index * 7 + (track + 1) * 13) % 40)
            velocity = 40 + rng.randrange(80)
            notes[track].append((start, min(end_tick, start + duration), pitch, velocity))
    return notes


def polyphonic_metadata(path: Path) -> dict[str, object]:
    notes = irregular_polyphony(seed=1, attacks=48, end_tick=12 * 4 * PPQ)
    write_midi(
        path,
        [
            (0, mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0)),
            (0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(96), time=0)),
            (6 * 4 * PPQ, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(112), time=0)),
        ],
        notes,
    )
    return {"nominalBars": 12, "nominalMeters": ["4/4"]}


def meter_change(path: Path) -> dict[str, object]:
    notes = irregular_polyphony(seed=2, attacks=64, end_tick=16 * 3 * PPQ)
    change_tick = 8 * 3 * PPQ
    write_midi(
        path,
        [
            (0, mido.MetaMessage("time_signature", numerator=3, denominator=4, time=0)),
            (0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(84), time=0)),
            (change_tick, mido.MetaMessage("time_signature", numerator=6, denominator=8, time=0)),
            (change_tick, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(104), time=0)),
        ],
        notes,
    )
    return {"nominalBars": 16, "nominalMeters": ["3/4", "6/8"], "meterChangeTick": change_tick}


def ambiguous_syncopated(path: Path) -> dict[str, object]:
    notes = irregular_polyphony(seed=3, attacks=80, end_tick=20 * 4 * PPQ)
    write_midi(
        path,
        [
            (0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(90), time=0)),
            (10 * 4 * PPQ, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(108), time=0)),
        ],
        notes,
    )
    return {"nominalBars": 20, "nominalMeters": []}


def inventory(path: Path, nominal: dict[str, object]) -> dict[str, object]:
    midi = mido.MidiFile(path)
    attacks: Counter[int] = Counter()
    note_count = 0
    note_tracks = 0
    tempo_events = 0
    meter_events = 0
    for track in midi.tracks:
        tick = 0
        track_notes = 0
        for message in track:
            tick += message.time
            if message.type == "note_on" and message.velocity > 0:
                note_count += 1
                track_notes += 1
                attacks[tick] += 1
            elif message.type == "set_tempo":
                tempo_events += 1
            elif message.type == "time_signature":
                meter_events += 1
        if track_notes:
            note_tracks += 1
    return {
        "filename": path.name,
        "sha256": sha256(path),
        "ppq": midi.ticks_per_beat,
        "tracks": len(midi.tracks),
        "noteTracks": note_tracks,
        "notes": note_count,
        "simultaneousAttacks": sum(count >= 2 for count in attacks.values()),
        "tempoEvents": tempo_events,
        "tempoChanges": max(0, tempo_events - 1),
        "timeSignatureEvents": meter_events,
        "timeSignatureChanges": max(0, meter_events - 1),
        **nominal,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    cases = []
    for filename, builder in (
        ("polyphonic-metadata.mid", polyphonic_metadata),
        ("meter-change.mid", meter_change),
        ("ambiguous-syncopated.mid", ambiguous_syncopated),
    ):
        path = args.output / filename
        cases.append(inventory(path, builder(path)))
    registry = {"schemaVersion": "1.0", "cases": cases}
    registry_path = args.output.parent / "cases.json"
    registry_path.write_text(
        json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(registry, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
