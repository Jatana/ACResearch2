import unittest

from midi_notation.midi_events import MidiDiagnosticError, MidiEvent, pair_notes


def event(tick, kind, *, track=0, order=0, note=60, velocity=0, channel=0):
    return MidiEvent(tick=tick, track=track, order=order, type=kind, note=note, velocity=velocity, channel=channel)


class TestMidiEvents(unittest.TestCase):
    def test_nonzero_note_on_and_note_off(self):
        notes, end = pair_notes([event(0, "note_on", velocity=90), event(480, "note_off")])
        self.assertEqual((len(notes), end, notes[0].sourceNoteId), (1, 480, "n-000001"))

    def test_zero_velocity_note_on_is_note_off(self):
        notes, _ = pair_notes([event(0, "note_on", velocity=90), event(120, "note_on", velocity=0, order=1)])
        self.assertEqual(notes[0].duration, 120)

    def test_fifo_overlap(self):
        notes, _ = pair_notes([
            event(0, "note_on", velocity=70, order=0),
            event(10, "note_on", velocity=80, order=1),
            event(20, "note_off", order=2),
            event(30, "note_off", order=3),
        ])
        self.assertEqual([(n.sourceStartTick, n.sourceEndTick) for n in notes], [(0, 20), (10, 30)])

    def test_same_tick_two_tracks_have_stable_order(self):
        notes, _ = pair_notes([
            event(0, "note_on", velocity=80, track=1, order=0, note=64),
            event(0, "note_on", velocity=80, track=0, order=0, note=60),
            event(100, "note_off", track=0, order=1, note=60),
            event(100, "note_off", track=1, order=1, note=64),
        ])
        self.assertEqual([n.pitch for n in notes], [60, 64])

    def test_unmatched_ending(self):
        with self.assertRaisesRegex(MidiDiagnosticError, "Unmatched"):
            pair_notes([event(1, "note_off")])

    def test_unclosed_start(self):
        with self.assertRaisesRegex(MidiDiagnosticError, "Unclosed"):
            pair_notes([event(1, "note_on", velocity=1)])

    def test_sustain_control_does_not_extend(self):
        notes, end = pair_notes([
            MidiEvent(0, 0, 0, "control_change", control=64, value=127),
            event(0, "note_on", velocity=80, order=1),
            event(100, "note_off", order=2),
            MidiEvent(200, 0, 3, "control_change", control=64, value=0),
        ])
        self.assertEqual((notes[0].sourceEndTick, end), (100, 100))

    def test_empty(self):
        self.assertEqual(pair_notes([]), ([], 0))

    def test_trailing_event_does_not_change_end_tick(self):
        notes, end = pair_notes([
            event(0, "note_on", velocity=80), event(100, "note_off"),
            MidiEvent(999, 0, 3, "set_tempo", tempo=500000),
        ])
        self.assertEqual((len(notes), end), (1, 100))

    def test_channels_are_separate(self):
        notes, _ = pair_notes([
            event(0, "note_on", velocity=80, channel=0),
            event(10, "note_on", velocity=80, channel=1),
            event(20, "note_off", channel=1),
            event(30, "note_off", channel=0),
        ])
        self.assertEqual([(n.channel, n.sourceEndTick) for n in notes], [(0, 30), (1, 20)])


if __name__ == "__main__":
    unittest.main()
