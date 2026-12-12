import unittest

from midi_notation.maestro import (
    compare_simultaneity,
    simultaneity_from_document,
    simultaneity_from_events,
    simultaneity_from_source_notes,
)
from midi_notation.midi_events import MidiEvent, SourceNote


class TestMaestroSimultaneity(unittest.TestCase):
    def setUp(self):
        self.events = [
            MidiEvent(0, 0, 0, "note_on", note=60, velocity=80),
            MidiEvent(0, 1, 0, "note_on", note=64, velocity=90),
            MidiEvent(10, 0, 1, "note_on", note=60, velocity=0),
            MidiEvent(10, 1, 1, "note_off", note=64, velocity=0),
        ]
        self.notes = [
            SourceNote(0, 10, 60, 80, 0, 0, 0, "n-000001"),
            SourceNote(0, 10, 64, 90, 1, 0, 0, "n-000002"),
        ]

    def test_event_and_canonical_maps_count_simultaneous_notes(self):
        self.assertEqual(simultaneity_from_events(self.events), {0: 2})
        self.assertEqual(simultaneity_from_source_notes(self.notes), {0: 2})

    def test_tie_segments_are_deduplicated_by_source_id(self):
        document = {
            "notes": [
                {"sourceNoteId": "n-000001", "sourceStartTick": 0},
                {"sourceNoteId": "n-000001", "sourceStartTick": 0},
                {"sourceNoteId": "n-000002", "sourceStartTick": 0},
            ]
        }
        self.assertEqual(simultaneity_from_document(document), {0: 2})
        self.assertTrue(compare_simultaneity(self.events, self.notes, document)["passed"])

    def test_mismatch_fails_and_changed_source_tick_is_rejected(self):
        mismatch = {"notes": [{"sourceNoteId": "n-000001", "sourceStartTick": 0}]}
        self.assertFalse(compare_simultaneity(self.events, self.notes, mismatch)["passed"])
        invalid = {
            "notes": [
                {"sourceNoteId": "n-000001", "sourceStartTick": 0},
                {"sourceNoteId": "n-000001", "sourceStartTick": 1},
            ]
        }
        with self.assertRaisesRegex(ValueError, "sourceStartTick changes"):
            simultaneity_from_document(invalid)


if __name__ == "__main__":
    unittest.main()
