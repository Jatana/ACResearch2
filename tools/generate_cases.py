#!/usr/bin/env python3
"""Create or verify the immutable protocol-v1 MIDI reference cases."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import mido

from midi_notation.midi_events import read_midi
from midi_notation.validation import validate_document


PPQ = 480
FIXTURES = ROOT / "protocol" / "v1" / "fixtures"
EXPECTED = ROOT / "protocol" / "v1" / "expected"
CASES_PATH = ROOT / "protocol" / "v1" / "cases.json"
APPROVALS_PATH = ROOT / "protocol" / "v1" / "expected-approvals.json"
CASE_IDS = (
    "meter-44",
    "meter-34",
    "meter-68",
    "leading-rest",
    "pickup",
    "shifted-phase",
    "conflicting-meta",
    "meter-change",
    "ambiguous-short",
    "tie-one-bar",
    "tie-many-bars",
    "multitrack-simultaneous",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def patterned_notes(
    numerator: int,
    denominator: int,
    *,
    start: int = 0,
    bars: int = 4,
    track: int = 0,
    skip: set[int] | None = None,
    include_eighths: bool = False,
) -> tuple[list[dict[str, int]], int]:
    beat_count = numerator if denominator == 4 else numerator // 3
    beat = PPQ if denominator == 4 else PPQ * 3 // 2
    bar = beat_count * beat
    profiles = {
        2: (127, 64),
        3: (127, 64, 64),
        4: (127, 64, 95, 64),
    }
    notes: list[dict[str, int]] = []
    skipped = skip or set()
    for bar_index in range(bars):
        for beat_index in range(beat_count):
            tick = start + bar_index * bar + beat_index * beat
            if tick not in skipped:
                notes.append(
                    {
                        "track": track,
                        "start": tick,
                        "end": tick + beat // 2,
                        "pitch": 60 + beat_index,
                        "velocity": profiles[beat_count][beat_index],
                        "channel": 0,
                    }
                )
            if include_eighths and denominator == 4:
                notes.append(
                    {
                        "track": track,
                        "start": tick + PPQ // 2,
                        "end": tick + 3 * PPQ // 4,
                        "pitch": 67,
                        "velocity": 24,
                        "channel": 0,
                    }
                )
    return notes, start + bars * bar


def case_specs() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}
    notes, _ = patterned_notes(4, 4, include_eighths=True)
    specs["meter-44"] = {"midiType": 0, "notes": notes, "meta": []}
    notes, _ = patterned_notes(3, 4)
    specs["meter-34"] = {"midiType": 1, "notes": notes, "meta": []}
    notes, _ = patterned_notes(6, 8)
    specs["meter-68"] = {"midiType": 1, "notes": notes, "meta": []}
    notes, _ = patterned_notes(4, 4, skip={0})
    specs["leading-rest"] = {"midiType": 1, "notes": notes, "meta": []}
    notes, _ = patterned_notes(4, 4, start=PPQ)
    specs["pickup"] = {"midiType": 1, "notes": notes, "meta": []}
    notes, _ = patterned_notes(4, 4, start=2 * PPQ)
    specs["shifted-phase"] = {"midiType": 1, "notes": notes, "meta": []}
    notes, _ = patterned_notes(4, 4)
    specs["conflicting-meta"] = {
        "midiType": 1,
        "notes": notes,
        "meta": [{"track": 0, "tick": 0, "type": "time_signature", "numerator": 3, "denominator": 4}],
    }
    first, first_end = patterned_notes(4, 4)
    second, _ = patterned_notes(6, 8, start=first_end)
    specs["meter-change"] = {"midiType": 1, "notes": first + second, "meta": []}
    specs["ambiguous-short"] = {
        "midiType": 1,
        "notes": [{"track": 0, "start": 0, "end": 240, "pitch": 59, "velocity": 80, "channel": 0}],
        "meta": [],
    }
    notes, _ = patterned_notes(4, 4)
    notes.append({"track": 0, "start": 1800, "end": 2040, "pitch": 72, "velocity": 70, "channel": 0})
    specs["tie-one-bar"] = {"midiType": 1, "notes": notes, "meta": []}
    notes, _ = patterned_notes(4, 4)
    notes.append({"track": 0, "start": 1800, "end": 6000, "pitch": 48, "velocity": 70, "channel": 0})
    specs["tie-many-bars"] = {"midiType": 1, "notes": notes, "meta": []}
    left, _ = patterned_notes(4, 4, track=0)
    right = [
        {**note, "track": 1, "pitch": note["pitch"] + 12, "velocity": max(1, note["velocity"] // 2)}
        for note in left
    ]
    specs["multitrack-simultaneous"] = {"midiType": 1, "notes": left + right, "meta": []}
    return specs


def write_midi(path: Path, spec: dict[str, Any]) -> None:
    track_count = max(
        [item.get("track", 0) for item in spec["notes"] + spec["meta"]] + [0]
    ) + 1
    if spec["midiType"] == 0 and track_count != 1:
        raise ValueError("type-0 fixture may contain only one track")
    midi = mido.MidiFile(type=spec["midiType"], ticks_per_beat=PPQ)
    for track_index in range(track_count):
        track = mido.MidiTrack()
        absolute: list[tuple[int, int, int, mido.Message | mido.MetaMessage]] = []
        sequence = 0
        for item in spec["meta"]:
            if item.get("track", 0) != track_index:
                continue
            if item["type"] == "time_signature":
                message = mido.MetaMessage(
                    "time_signature",
                    numerator=item["numerator"],
                    denominator=item["denominator"],
                    time=0,
                )
            else:
                raise ValueError(f"unsupported meta event: {item['type']}")
            absolute.append((item["tick"], 0, sequence, message))
            sequence += 1
        for item in spec["notes"]:
            if item["track"] != track_index:
                continue
            absolute.append(
                (
                    item["start"],
                    2,
                    sequence,
                    mido.Message(
                        "note_on",
                        channel=item["channel"],
                        note=item["pitch"],
                        velocity=item["velocity"],
                        time=0,
                    ),
                )
            )
            sequence += 1
            absolute.append(
                (
                    item["end"],
                    1,
                    sequence,
                    mido.Message(
                        "note_off",
                        channel=item["channel"],
                        note=item["pitch"],
                        velocity=0,
                        time=0,
                    ),
                )
            )
            sequence += 1
        previous = 0
        for tick, _, _, message in sorted(absolute, key=lambda row: row[:3]):
            message.time = tick - previous
            previous = tick
            track.append(message)
        track.append(mido.MetaMessage("end_of_track", time=0))
        midi.tracks.append(track)
    path.parent.mkdir(parents=True, exist_ok=True)
    midi.save(path)


def event_inventory(path: Path) -> list[dict[str, Any]]:
    _, events = read_midi(path)
    result: list[dict[str, Any]] = []
    for event in events:
        row = {"tick": event.tick, "track": event.track, "order": event.order, "type": event.type}
        for field in ("channel", "note", "velocity", "control", "value", "tempo", "numerator", "denominator"):
            value = getattr(event, field)
            if value is not None and (field not in ("velocity", "channel") or event.type in ("note_on", "note_off")):
                row[field] = value
        result.append(row)
    return result


def update() -> None:
    """Regenerate MIDI fixtures and hashes without rewriting approved JSON."""
    FIXTURES.mkdir(parents=True, exist_ok=True)
    cases = []
    for case_id, spec in case_specs().items():
        midi_path = FIXTURES / f"{case_id}.mid"
        expected_path = EXPECTED / f"{case_id}.json"
        if not expected_path.is_file():
            raise FileNotFoundError(
                f"approved expected JSON is missing: {expected_path}"
            )
        write_midi(midi_path, spec)
        document = json.loads(expected_path.read_text(encoding="utf-8"))
        validate_document(document)
        cases.append(
            {
                "id": case_id,
                "required": True,
                "fixturePath": str(midi_path.relative_to(ROOT)),
                "fixtureSha256": sha256(midi_path),
                "expectedPath": str(expected_path.relative_to(ROOT)),
                "expectedSha256": sha256(expected_path),
                "midiType": spec["midiType"],
                "expectedStatus": document["status"],
                "events": event_inventory(midi_path),
            }
        )
    CASES_PATH.write_text(
        json.dumps(
            {
                "protocolVersion": "1",
                "expectedApprovalsPath": str(APPROVALS_PATH.relative_to(ROOT)),
                "cases": cases,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def verify() -> None:
    manifest = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    approvals = json.loads(APPROVALS_PATH.read_text(encoding="utf-8"))
    cases = manifest["cases"]
    ids = tuple(item["id"] for item in cases)
    if ids != CASE_IDS:
        raise AssertionError(f"case order mismatch: {ids}")
    if len(cases) != 12 or not all(item["required"] is True for item in cases):
        raise AssertionError("protocol v1 must contain exactly 12 required cases")
    if manifest.get("expectedApprovalsPath") != str(APPROVALS_PATH.relative_to(ROOT)):
        raise AssertionError("expected approvals path is not pinned")
    approved = {item["id"]: item for item in approvals["cases"]}
    if set(approved) != set(CASE_IDS):
        raise AssertionError("manual expected approvals do not cover all cases")
    for item in cases:
        midi_path = ROOT / item["fixturePath"]
        expected_path = ROOT / item["expectedPath"]
        if sha256(midi_path) != item["fixtureSha256"]:
            raise AssertionError(f"fixture hash mismatch: {item['id']}")
        if sha256(expected_path) != item["expectedSha256"]:
            raise AssertionError(f"expected hash mismatch: {item['id']}")
        if approved[item["id"]]["expectedSha256"] != item["expectedSha256"]:
            raise AssertionError(f"manual approval hash mismatch: {item['id']}")
        midi = mido.MidiFile(midi_path)
        if midi.type != item["midiType"] or midi.ticks_per_beat != PPQ:
            raise AssertionError(f"MIDI header mismatch: {item['id']}")
        if event_inventory(midi_path) != item["events"]:
            raise AssertionError(f"event order mismatch: {item['id']}")
        expected = json.loads(expected_path.read_text(encoding="utf-8"))
        validate_document(expected)
        if expected["status"] != item["expectedStatus"]:
            raise AssertionError(f"status mismatch: {item['id']}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--update",
        action="store_true",
        help="rewrite MIDI fixtures and manifest hashes; approved expected JSON is immutable",
    )
    args = parser.parse_args()
    if args.update:
        update()
    verify()


if __name__ == "__main__":
    main()
