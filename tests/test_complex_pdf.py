import copy
import hashlib
import json
import unittest

from midi_notation.export_grid import prepare_export_document
from midi_notation.midi_events import MidiEvent, pair_notes
from midi_notation.quantization import preserve_unquantized


PPQ = 480


def note_events(count=16):
    events = []
    order = 0
    for index in range(count):
        start = index * 300 + (60 if index % 3 == 1 else 0)
        pitch = 48 + index
        events.append(MidiEvent(start, 1, order, "note_on", 0, pitch, 80 + index))
        order += 1
        events.append(MidiEvent(start + 180, 1, order, "note_off", 0, pitch, 0))
        order += 1
    return events


def ambiguous_document(events):
    notes, end_tick = pair_notes(events)
    return {
        "schemaVersion": "1.0",
        "status": "ambiguous",
        "ppq": PPQ,
        "endTick": end_tick,
        "notes": preserve_unquantized(notes),
        "barsTicks": [],
        "meter": None,
        "meterConfidence": 0,
        "meterSegments": [
            {
                "startTick": 0,
                "status": "ambiguous",
                "numerator": None,
                "denominator": None,
                "confidence": 0,
            }
        ],
    }


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class TestComplexPdfExportGrid(unittest.TestCase):
    def test_priority_one_reuses_recognized_document_without_mutation(self):
        document = {
            "schemaVersion": "1.0",
            "status": "recognized",
            "ppq": PPQ,
            "endTick": 1920,
            "notes": [],
            "barsTicks": [0],
            "meter": {"numerator": 4, "denominator": 4},
            "meterConfidence": 0.8,
            "meterSegments": [
                {
                    "startTick": 0,
                    "status": "recognized",
                    "numerator": 4,
                    "denominator": 4,
                    "confidence": 0.8,
                }
            ],
        }
        original = copy.deepcopy(document)
        exported = prepare_export_document(document, [])
        self.assertEqual(exported["exportGrid"]["source"], "recognized-document")
        self.assertFalse(exported["exportGrid"]["preliminary"])
        self.assertEqual(document, original)

    def test_priority_two_uses_sorted_midi_time_signatures(self):
        events = [
            MidiEvent(0, 0, 2, "time_signature", numerator=4, denominator=4),
            MidiEvent(0, 0, 1, "time_signature", numerator=3, denominator=4),
            MidiEvent(1920, 0, 3, "time_signature", numerator=6, denominator=8),
            *note_events(),
        ]
        document = ambiguous_document(events)
        before = digest(document)
        exported = prepare_export_document(document, events)
        self.assertEqual(exported["exportGrid"]["source"], "midi-time-signature")
        self.assertFalse(exported["exportGrid"]["preliminary"])
        self.assertEqual(
            [
                (item["startTick"], item["numerator"], item["denominator"])
                for item in exported["meterSegments"]
            ],
            [(0, 3, 4), (1920, 6, 8)],
        )
        self.assertEqual(digest(document), before)

    def test_priority_three_handles_missing_time_signature(self):
        events = note_events()
        document = ambiguous_document(events)
        exported = prepare_export_document(document, events)
        self.assertEqual(exported["exportGrid"]["source"], "fallback-minimum-error")
        self.assertTrue(exported["exportGrid"]["preliminary"])
        selected = exported["exportGrid"]["selected"]
        ranking = (
            selected["totalError"],
            ((2, 4), (3, 4), (4, 4), (6, 8), (9, 8), (12, 8)).index(
                (selected["numerator"], selected["denominator"])
            ),
            selected["phaseTick"],
        )
        candidate_ranks = [
            (
                candidate["totalError"],
                ((2, 4), (3, 4), (4, 4), (6, 8), (9, 8), (12, 8)).index(
                    (candidate["numerator"], candidate["denominator"])
                ),
                candidate["phaseTick"],
            )
            for candidate in exported["exportGrid"]["candidates"]
        ]
        self.assertEqual(ranking, min(candidate_ranks))

    def test_time_signature_after_tick_zero_falls_back_for_whole_file(self):
        events = [
            MidiEvent(120, 0, 0, "time_signature", numerator=4, denominator=4),
            *note_events(),
        ]
        document = ambiguous_document(events)
        before = digest(document)
        exported = prepare_export_document(document, events)
        self.assertEqual(exported["exportGrid"]["source"], "fallback-minimum-error")
        self.assertEqual(
            exported["exportGrid"]["ignoredFirstSupportedTimeSignatureTick"], 120
        )
        self.assertEqual(exported["meterSegments"][0]["startTick"], 0)
        self.assertEqual(digest(document), before)


if __name__ == "__main__":
    unittest.main()
