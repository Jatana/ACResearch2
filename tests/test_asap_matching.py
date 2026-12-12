from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from midi_notation.asap import (
    build_tempo_map,
    matching_metrics,
    monotone_match,
    partition_predictions,
    predicted_beats,
    seconds_to_tick,
)
from midi_notation.run_asap import _reset_item_dir


class TestAsapMatching(unittest.TestCase):
    def test_maximum_pairs_precede_minimum_error(self):
        self.assertEqual(
            monotone_match([0, 4], [2, 6], 4),
            [(0, 2, 2), (4, 6, 2)],
        )

    def test_minimum_error_breaks_equal_cardinality(self):
        self.assertEqual(monotone_match([0, 5], [3], 3), [(5, 3, 2)])

    def test_reference_cannot_be_reused_and_tolerance_is_inclusive(self):
        pairs = monotone_match([0, 1], [0], 1)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(monotone_match([0], [8], 8), [(0, 8, 8)])
        self.assertEqual(monotone_match([0], [9], 8), [])

    def test_pairs_are_monotone_and_never_cross(self):
        pairs = monotone_match([0, 5, 10], [4, 6], 6)
        self.assertEqual(len(pairs), 2)
        self.assertEqual(
            pairs,
            sorted(pairs, key=lambda pair: (pair[0], pair[1])),
        )
        self.assertEqual(
            [reference for _, reference, _ in pairs],
            sorted(reference for _, reference, _ in pairs),
        )

    def test_metrics_use_nearest_rank_and_zero_denominators(self):
        metric, errors = matching_metrics([0, 8], [1, 10], 3)
        self.assertEqual(errors, [1, 2])
        self.assertEqual(metric["TP"], 2)
        self.assertEqual(metric["p95AbsoluteErrorTicks"], 2)
        empty, _ = matching_metrics([], [], 3)
        self.assertEqual((empty["precision"], empty["recall"], empty["f1"]), (0, 0, 0))

    def test_br_predictions_are_separate(self):
        regular, special = partition_predictions([0, 10, 20], [11], 2)
        self.assertEqual(regular, [0, 20])
        self.assertEqual(special, [10])

    def test_seconds_round_half_to_even(self):
        tempo_map = build_tempo_map([], 480)
        self.assertEqual(seconds_to_tick(Decimal(1) / 1920, 480, tempo_map), 0)
        self.assertEqual(seconds_to_tick(Decimal(3) / 1920, 480, tempo_map), 2)

    def test_pickup_beats_continue_back_from_first_downbeat(self):
        document = {
            "status": "recognized",
            "ppq": 480,
            "endTick": 2880,
            "barsTicks": [0, 960],
            "meterSegments": [
                {
                    "startTick": 0,
                    "status": "recognized",
                    "numerator": 4,
                    "denominator": 4,
                    "confidence": 1,
                }
            ],
        }
        beats, downbeats = predicted_beats(document)
        self.assertEqual(beats, [0, 480, 960, 1440, 1920, 2400])
        self.assertEqual(downbeats, [960])

    def test_attempt_directory_is_cleared_before_rerun(self):
        with tempfile.TemporaryDirectory() as temporary:
            item_dir = Path(temporary) / "asap-case"
            item_dir.mkdir()
            (item_dir / "actual.json").write_text("stale", encoding="utf-8")
            (item_dir / "run.json").write_text("stale", encoding="utf-8")
            _reset_item_dir(item_dir)
            self.assertTrue(item_dir.is_dir())
            self.assertEqual(list(item_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
