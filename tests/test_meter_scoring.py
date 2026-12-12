import copy
import unittest
from unittest.mock import patch

from midi_notation.config import load_config
from midi_notation.meter import Candidate, METER_ORDER, choose_grid, score_phase, score_segment
from midi_notation.midi_events import SourceNote


PPQ = 480


def note(start, end=None, pitch=60, velocity=100, index=1):
    return SourceNote(start, end if end is not None else start + 120, pitch, velocity, 0, index, 0, f"n-{index:06d}")


class TestMeterScoring(unittest.TestCase):
    def test_straight_and_triplet_grid_selection(self):
        self.assertEqual(choose_grid([0, 120, 240, 360], 0, PPQ), 120)
        self.assertEqual(choose_grid([0, 160, 320, 480], 0, PPQ), 160)
        self.assertEqual(choose_grid([0], 0, PPQ), 120)
        self.assertEqual(choose_grid([2, 62], 0, PPQ), 160)

    def test_all_six_meter_families_are_recognizable(self):
        patterns = {
            (2, 4): (480, (127, 64)),
            (9, 8): (720, (127, 64, 64)),
            (12, 8): (720, (127, 64, 95, 64)),
        }
        for expected_meter, (step, velocities) in patterns.items():
            source = []
            index = 1
            for bar in range(12):
                for beat, velocity in enumerate(velocities):
                    tick = (bar * len(velocities) + beat) * step
                    source.append(
                        note(
                            tick,
                            tick + step // 2,
                            pitch=60 + beat,
                            velocity=velocity,
                            index=index,
                        )
                    )
                    index += 1
            end_tick = source[-1].sourceStartTick + step
            with self.subTest(meter=expected_meter):
                segment, _, phase = score_segment(
                    source,
                    PPQ,
                    0,
                    end_tick,
                    initial=True,
                )
                self.assertEqual(segment["status"], "recognized")
                self.assertEqual(
                    (segment["numerator"], segment["denominator"]),
                    expected_meter,
                )
                self.assertGreater(segment["confidence"], 0)
                self.assertEqual(phase, 0)

    def test_error_components_phase_and_partial_bars(self):
        notes = [note(tick, velocity=127 if tick % 1920 == 0 else 64, index=i) for i, tick in enumerate(range(0, 3840, 480), 1)]
        candidate = score_phase(notes, PPQ, 0, 3840, 4, 4, 0)
        self.assertEqual(candidate.phaseTick, 0)
        self.assertEqual(candidate.uniqueOnsets, 8)
        self.assertEqual(candidate.fullBars, 2)
        self.assertEqual(candidate.onsetError, 0)
        expected_accent_error = sum(
            abs(observed - expected)
            for observed, expected in zip(
                (1, 64 / 127, 64 / 127, 64 / 127) * 2,
                (1, 0.5, 0.75, 0.5) * 2,
            )
        ) / 8
        self.assertAlmostEqual(candidate.accentError, expected_accent_error, places=12)
        self.assertAlmostEqual(candidate.totalError, expected_accent_error / 2, places=12)
        shifted = score_phase(notes, PPQ, 0, 3800, 4, 4, 120)
        self.assertEqual(shifted.fullBars, 1)
        with patch("midi_notation.meter.choose_grid", return_value=120):
            off_grid = score_phase([note(30)], PPQ, 0, 1920, 4, 4, 0)
        self.assertEqual(off_grid.onsetError, 0.5)

    def test_grid_choice_uses_only_boundaries_from_the_current_bar(self):
        source = [
            note(0, 120, index=1),
            note(2000, 2200, index=2),
        ]
        seen = []

        def record(boundaries, bar_start, _ppq, _config):
            seen.append((tuple(boundaries), bar_start))
            return 120

        with patch("midi_notation.meter.choose_grid", side_effect=record):
            score_phase(source, PPQ, 0, 3840, 4, 4, 0)
        self.assertEqual([bar for _, bar in seen], [0, 1920])
        self.assertTrue(all(0 <= tick <= 1920 for tick in seen[0][0]))
        self.assertTrue(all(1920 <= tick <= 3840 for tick in seen[1][0]))

    def test_equal_errors_are_ambiguous_and_order_is_fixed(self):
        notes = [note(tick, velocity=90, index=i) for i, tick in enumerate(range(0, 12000, 480), 1)]

        def equal_candidate(
            _notes,
            _ppq,
            _start,
            _end,
            numerator,
            denominator,
            phase_tick,
            *_args,
            **_kwargs,
        ):
            return Candidate(
                numerator,
                denominator,
                phase_tick,
                0.2,
                0.4,
                0.3,
                25,
                2,
            )

        with patch("midi_notation.meter.score_phase", side_effect=equal_candidate):
            segment, error, phase = score_segment(
                notes,
                PPQ,
                0,
                12000,
                initial=True,
            )
        self.assertEqual(segment["status"], "ambiguous")
        self.assertEqual(segment["confidence"], 0)
        self.assertEqual(error, 0.3)
        self.assertIsNone(phase)
        self.assertEqual(
            [
                (item["numerator"], item["denominator"], item["totalError"])
                for item in segment["candidates"]
            ],
            [(numerator, denominator, 0.3) for numerator, denominator in METER_ORDER],
        )

    def test_one_admissible_meter_remains_ambiguous(self):
        config = load_config()
        config["minimums"]["fullBars"] = 4
        notes = [note(tick, index=i) for i, tick in enumerate(range(0, 3840, 480), 1)]
        segment, _, _ = score_segment(notes, PPQ, 0, 3840, initial=False, config=config)
        self.assertEqual(segment["status"], "ambiguous")
        self.assertEqual(segment["confidence"], 0)
        self.assertEqual(
            [(item["numerator"], item["denominator"]) for item in segment["candidates"]],
            [(2, 4)],
        )
        self.assertEqual(len(segment["rejectedCandidates"]), 5)

    def test_two_best_errors_are_exact(self):
        notes = [
            note(
                tick,
                velocity=127 if tick % 1920 == 0 else 64,
                index=index,
            )
            for index, tick in enumerate(range(0, 12000, 480), 1)
        ]
        config = copy.deepcopy(load_config())
        config["thresholds"]["recognitionRelativeGap"] = 2.0
        segment, error, phase = score_segment(
            notes,
            PPQ,
            0,
            12000,
            initial=True,
            config=config,
        )
        ordered = sorted(
            segment["candidates"],
            key=lambda item: (
                item["totalError"],
                METER_ORDER.index((item["numerator"], item["denominator"])),
            ),
        )
        self.assertEqual(segment["status"], "ambiguous")
        self.assertIsNone(phase)
        self.assertEqual(
            [
                (item["numerator"], item["denominator"], item["totalError"])
                for item in ordered[:2]
            ],
            [
                (4, 4, 0.030472440945),
                (2, 4, 0.060472440945),
            ],
        )
        self.assertEqual(error, 0.030472440945)

    def test_all_rejected_reason_priority_and_full_bar_maximum(self):
        notes = [note(100, index=1)]
        segment, error, _ = score_segment(notes, PPQ, 0, 5000, initial=True)
        self.assertEqual(segment["candidates"], [])
        self.assertEqual(error, 1)
        self.assertEqual(len(segment["rejectedCandidates"]), 6)
        self.assertTrue(all(item["reason"] == "insufficient_onsets" for item in segment["rejectedCandidates"]))
        expected_max_24 = max((5000 - phase) // 960 for phase in (0, 100))
        self.assertEqual(segment["rejectedCandidates"][0]["fullBars"], expected_max_24)

        enough_onsets = [note(tick, index=index) for index, tick in enumerate((0, 120, 240, 360), 1)]
        rejected, _, _ = score_segment(enough_onsets, PPQ, 0, 480, initial=True)
        self.assertEqual(rejected["candidates"], [])
        self.assertTrue(
            all(
                item["reason"] == "insufficient_full_bars"
                for item in rejected["rejectedCandidates"]
            )
        )

    def test_total_error_matches_public_capped_components(self):
        crowded = [
            note(tick, tick + 120, velocity=127, index=index)
            for index, tick in enumerate(range(0, 80, 10), 1)
        ]
        candidate = score_phase(crowded, PPQ, 0, 3840, 4, 4, 0)
        self.assertEqual(candidate.accentError, 1.0)
        self.assertAlmostEqual(
            candidate.totalError,
            (candidate.onsetError + candidate.accentError) / 2,
            places=12,
        )


if __name__ == "__main__":
    unittest.main()
