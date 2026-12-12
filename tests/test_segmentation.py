import unittest
from unittest.mock import patch

from midi_notation.midi_events import SourceNote
from midi_notation.segmentation import _state_rank, segment_document


def notes(onsets, duration=120):
    return [SourceNote(tick, tick + duration, 60 + (i % 4), 90, 0, i, 0, f"n-{i:06d}") for i, tick in enumerate(onsets, 1)]


class TestSegmentation(unittest.TestCase):
    def test_empty_midi(self):
        result = segment_document([], 480, 0)
        self.assertEqual(result.status, "ambiguous")
        self.assertEqual(result.segments[0]["startTick"], 0)
        self.assertEqual(len(result.segments[0]["rejectedCandidates"]), 6)

    def test_covers_document_and_uses_unique_onsets(self):
        source = notes([0, 0, 480, 960, 1440, 1920, 2400, 2880, 3360])
        result = segment_document(source, 480, 3840)
        self.assertEqual([segment["startTick"] for segment in result.segments], [0])
        self.assertEqual(result.cost, 0.0625)
        for segment in result.segments:
            for candidate in segment.get("candidates", []):
                self.assertEqual(candidate["uniqueOnsets"], 8)

    def test_state_rank_applies_every_tie_break_in_order(self):
        recognized_24 = {
            "status": "recognized",
            "numerator": 2,
            "denominator": 4,
        }
        recognized_34 = {
            "status": "recognized",
            "numerator": 3,
            "denominator": 4,
        }
        ambiguous = {
            "status": "ambiguous",
            "numerator": None,
            "denominator": None,
        }
        one_segment = _state_rank(0.5, [recognized_34], (0,))
        two_segments = _state_rank(
            0.5,
            [recognized_24, recognized_24],
            (0, 960),
        )
        self.assertLess(one_segment, two_segments)
        self.assertLess(
            _state_rank(0.5, [recognized_34], (0, 960)),
            _state_rank(0.5, [recognized_34], (0, 1440)),
        )
        self.assertLess(
            _state_rank(0.5, [recognized_24], (0,)),
            _state_rank(0.5, [recognized_34], (0,)),
        )
        self.assertLess(
            _state_rank(0.5, [recognized_34], (0,)),
            _state_rank(0.5, [ambiguous], (0,)),
        )

    def test_tie_break_is_deterministic(self):
        source = notes(range(0, 7680, 480))
        first = segment_document(source, 480, 7680)
        second = segment_document(source, 480, 7680)
        self.assertEqual((first.segments, first.phases, first.cost), (second.segments, second.phases, second.cost))

    def test_partial_status_has_real_coverage_counts_and_cost(self):
        source = []
        index = 1
        for bar in range(12):
            for beat, velocity in enumerate((127, 64, 95, 64)):
                tick = (bar * 4 + beat) * 480
                source.append(
                    SourceNote(
                        tick,
                        tick + 240,
                        60 + beat,
                        velocity,
                        0,
                        index,
                        0,
                        f"n-{index:06d}",
                    )
                )
                index += 1
        base_end = source[-1].sourceStartTick + 480
        tail_start = base_end + 4 * 1920
        for offset in (17, 173, 431, 997):
            source.append(
                SourceNote(
                    tail_start + offset,
                    tail_start + offset + 60,
                    70,
                    100,
                    0,
                    index,
                    0,
                    f"n-{index:06d}",
                )
            )
            index += 1
        end_tick = source[-1].sourceEndTick

        result = segment_document(source, 480, end_tick)

        self.assertEqual(result.status, "partial")
        self.assertEqual(
            [(segment["startTick"], segment["status"]) for segment in result.segments],
            [(0, "recognized"), (22560, "ambiguous")],
        )
        self.assertAlmostEqual(result.cost, 0.10145685549921155, places=12)
        boundaries = [segment["startTick"] for segment in result.segments] + [end_tick]
        unique_onsets = sorted({item.sourceStartTick for item in source})
        for segment_index, segment in enumerate(result.segments):
            expected_unique = sum(
                boundaries[segment_index] <= onset < boundaries[segment_index + 1]
                for onset in unique_onsets
            )
            for item in segment.get("candidates", []) + segment.get("rejectedCandidates", []):
                self.assertEqual(item["uniqueOnsets"], expected_unique)

    def test_long_document_scores_a_bounded_number_of_intervals(self):
        source = notes(range(0, 400 * 480, 480))

        def recognized(*args, **kwargs):
            start_tick = args[2]
            return ({
                "startTick": start_tick,
                "status": "recognized",
                "numerator": 4,
                "denominator": 4,
                "confidence": 0.5,
            }, 0.1, start_tick)

        with patch("midi_notation.segmentation.score_segment", side_effect=recognized) as scorer:
            result = segment_document(source, 480, 400 * 480)

        self.assertEqual(result.status, "recognized")
        self.assertLessEqual(scorer.call_count, 16)

    def test_long_document_refines_a_meter_change_boundary(self):
        source = []
        index = 1
        for bar in range(40):
            for beat, velocity in enumerate((127, 64, 95, 64)):
                tick = (bar * 4 + beat) * 480
                source.append(SourceNote(
                    tick,
                    tick + 240,
                    60 + beat,
                    velocity,
                    0,
                    index,
                    0,
                    f"n-{index:06d}",
                ))
                index += 1
        change_tick = 40 * 4 * 480
        for bar in range(40):
            for beat, velocity in enumerate((127, 64)):
                tick = change_tick + bar * 3 * 480 + beat * 720
                source.append(SourceNote(
                    tick,
                    tick + 360,
                    60 + beat,
                    velocity,
                    0,
                    index,
                    0,
                    f"n-{index:06d}",
                ))
                index += 1

        result = segment_document(source, 480, change_tick + 40 * 3 * 480)

        self.assertEqual(result.status, "recognized")
        self.assertEqual(
            [
                (segment["startTick"], segment["numerator"], segment["denominator"])
                for segment in result.segments
            ],
            [(0, 4, 4), (change_tick, 6, 8)],
        )


if __name__ == "__main__":
    unittest.main()
