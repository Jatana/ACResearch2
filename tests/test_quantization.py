import unittest
from pathlib import Path

from midi_notation.converter import convert_events
from midi_notation.midi_events import MidiEvent, read_midi
from midi_notation.midi_events import SourceNote
from midi_notation.quantization import build_bars, preserve_unquantized, quantize_notes


class TestQuantization(unittest.TestCase):
    def test_partial_and_ambiguous_preserve_source(self):
        source = [SourceNote(7, 13, 60, 90, 0, 1, 0, "n-000001")]
        note = preserve_unquantized(source)[0]
        self.assertEqual((note["start"], note["dur"], note["tieSegment"]), (7, 6, "single"))
        self.assertTrue(all(note[field] is None for field in ("quantizedStartTick", "quantizedEndTick", "barIndex", "barOffsetTick")))

    def test_pickup_bars_and_end_boundary(self):
        segments = [{"startTick": 0, "status": "recognized", "numerator": 4, "denominator": 4, "confidence": .5}]
        bars = build_bars(segments, [480], 4320, 480)
        self.assertEqual(bars, [0, 480, 2400])
        source = [SourceNote(2300, 2400, 60, 90, 0, 1, 0, "n-000001")]
        result = quantize_notes(source, bars, 4320, 480)
        self.assertEqual(result[-1]["quantizedEndTick"], 2400)
        self.assertGreater(result[-1]["dur"], 0)

    def test_final_short_note_never_exceeds_end_tick(self):
        source = [SourceNote(995, 1000, 60, 90, 0, 1, 0, "n-000001")]
        result = quantize_notes(source, [0, 960], 1000, 480)
        self.assertEqual(result[-1]["quantizedEndTick"], 1000)
        self.assertGreater(result[-1]["dur"], 0)

    def test_final_partial_bar_is_kept_without_an_end_marker(self):
        segments = [
            {
                "startTick": 0,
                "status": "recognized",
                "numerator": 4,
                "denominator": 4,
                "confidence": 0.5,
            }
        ]
        bars = build_bars(segments, [0], 2500, 480)
        self.assertEqual(bars, [0, 1920])
        source = [SourceNote(2380, 2500, 60, 90, 0, 1, 0, "n-000001")]
        result = quantize_notes(source, bars, 2500, 480)
        self.assertEqual(result[-1]["quantizedEndTick"], 2500)
        self.assertGreater(result[-1]["dur"], 0)

    def test_trailing_event_does_not_change_full_conversion(self):
        fixture = (
            Path(__file__).resolve().parents[1]
            / "protocol"
            / "v1"
            / "fixtures"
            / "meter-44.mid"
        )
        ppq, events = read_midi(fixture)
        baseline = convert_events(ppq, events)
        with_trailing_event = convert_events(
            ppq,
            [
                *events,
                MidiEvent(
                    tick=baseline["endTick"] + 1000,
                    track=0,
                    order=999999,
                    type="set_tempo",
                    tempo=500000,
                ),
            ],
        )
        self.assertEqual(baseline["status"], "recognized")
        self.assertEqual(with_trailing_event, baseline)


if __name__ == "__main__":
    unittest.main()
