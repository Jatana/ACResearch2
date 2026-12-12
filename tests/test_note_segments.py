import unittest

from midi_notation.midi_events import SourceNote
from midi_notation.quantization import quantize_notes


class TestNoteSegments(unittest.TestCase):
    def test_hand_threshold_59_60(self):
        source = [
            SourceNote(0, 120, 59, 90, 0, 1, 0, "n-000001"),
            SourceNote(120, 240, 60, 90, 0, 2, 0, "n-000002"),
        ]
        result = quantize_notes(source, [0], 480, 480)
        self.assertEqual([note["hand"] for note in result], ["left", "right"])

    def test_one_and_many_bar_ties(self):
        source = [
            SourceNote(1800, 2040, 60, 90, 0, 1, 0, "n-000001"),
            SourceNote(1800, 6000, 48, 90, 0, 2, 0, "n-000002"),
        ]
        result = quantize_notes(source, [0, 1920, 3840, 5760], 6720, 480)
        by_id = {}
        for item in result:
            by_id.setdefault(item["sourceNoteId"], []).append(item)
        self.assertEqual([item["tieSegment"] for item in by_id["n-000001"]], ["start", "end"])
        self.assertEqual([item["tieSegment"] for item in by_id["n-000002"]], ["start", "middle", "middle", "end"])
        for segments in by_id.values():
            self.assertEqual(len({item["hand"] for item in segments}), 1)
            self.assertEqual(len({(item["sourceStartTick"], item["sourceEndTick"]) for item in segments}), 1)


if __name__ == "__main__":
    unittest.main()
