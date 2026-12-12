from bisect import bisect_right
from collections import defaultdict
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ROOT / "protocol" / "v1" / "expected"


def load(case_id):
    return json.loads((EXPECTED / f"{case_id}.json").read_text(encoding="utf-8"))


class TestProtocolExpected(unittest.TestCase):
    def test_leading_rest_pickup_and_shifted_phase_positions_are_exact(self):
        expected = {
            "leading-rest": {
                "barsTicks": [0, 1920, 3840, 5760],
                "barIndex": [0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3],
                "barOffsetTick": [480, 960, 1440, 0, 480, 960, 1440, 0, 480, 960, 1440, 0, 480, 960, 1440],
            },
            "pickup": {
                "barsTicks": [0, 480, 2400, 4320, 6240],
                "barIndex": [1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4],
                "barOffsetTick": [0, 480, 960, 1440, 0, 480, 960, 1440, 0, 480, 960, 1440, 0, 480, 960, 1440],
            },
            "shifted-phase": {
                "barsTicks": [0, 960, 2880, 4800, 6720],
                "barIndex": [1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4],
                "barOffsetTick": [0, 480, 960, 1440, 0, 480, 960, 1440, 0, 480, 960, 1440, 0, 480, 960, 1440],
            },
        }
        for case_id, positions in expected.items():
            document = load(case_id)
            with self.subTest(case=case_id, field="barsTicks"):
                self.assertEqual(document["barsTicks"], positions["barsTicks"])
            for field in ("barIndex", "barOffsetTick"):
                with self.subTest(case=case_id, field=field):
                    self.assertEqual([note[field] for note in document["notes"]], positions[field])

    def test_ambiguous_short_candidates_are_exact_and_ordered(self):
        segment = load("ambiguous-short")["meterSegments"][0]
        self.assertEqual(segment["candidates"], [])
        self.assertEqual(
            segment["rejectedCandidates"],
            [
                {"numerator": 2, "denominator": 4, "reason": "insufficient_onsets", "uniqueOnsets": 1, "fullBars": 0},
                {"numerator": 3, "denominator": 4, "reason": "insufficient_onsets", "uniqueOnsets": 1, "fullBars": 0},
                {"numerator": 4, "denominator": 4, "reason": "insufficient_onsets", "uniqueOnsets": 1, "fullBars": 0},
                {"numerator": 6, "denominator": 8, "reason": "insufficient_onsets", "uniqueOnsets": 1, "fullBars": 0},
                {"numerator": 9, "denominator": 8, "reason": "insufficient_onsets", "uniqueOnsets": 1, "fullBars": 0},
                {"numerator": 12, "denominator": 8, "reason": "insufficient_onsets", "uniqueOnsets": 1, "fullBars": 0},
            ],
        )

    def test_all_twelve_documents_have_correct_hands_and_tie_segments(self):
        paths = sorted(EXPECTED.glob("*.json"))
        self.assertEqual(len(paths), 12)
        saw_59 = False
        saw_60 = False
        for path in paths:
            document = json.loads(path.read_text(encoding="utf-8"))
            grouped = defaultdict(list)
            for note in document["notes"]:
                grouped[note["sourceNoteId"]].append(note)
                expected_hand = "right" if note["p"] >= 60 else "left"
                with self.subTest(case=path.stem, source=note["sourceNoteId"], field="hand"):
                    self.assertEqual(note["hand"], expected_hand)
                saw_59 = saw_59 or (note["p"] == 59 and note["hand"] == "left")
                saw_60 = saw_60 or (note["p"] == 60 and note["hand"] == "right")
                if document["status"] == "recognized":
                    bar_index = bisect_right(document["barsTicks"], note["start"]) - 1
                    self.assertEqual(note["barIndex"], bar_index)
                    self.assertEqual(note["barOffsetTick"], note["start"] - document["barsTicks"][bar_index])

            for source_id, source_notes in grouped.items():
                ordered = sorted(source_notes, key=lambda note: note["start"])
                self.assertEqual(len({note["p"] for note in ordered}), 1)
                self.assertEqual(len({note["hand"] for note in ordered}), 1)
                self.assertEqual(len({(note["sourceStartTick"], note["sourceEndTick"]) for note in ordered}), 1)
                expected_roles = ["single"] if len(ordered) == 1 else ["start", *(["middle"] * (len(ordered) - 2)), "end"]
                with self.subTest(case=path.stem, source=source_id, field="tieSegment"):
                    self.assertEqual([note["tieSegment"] for note in ordered], expected_roles)
                for left, right in zip(ordered, ordered[1:]):
                    self.assertEqual(left["start"] + left["dur"], right["start"])
                    self.assertIn(right["start"], document["barsTicks"])
        self.assertTrue(saw_59, "protocol cases must exercise pitch 59 on the left hand")
        self.assertTrue(saw_60, "protocol cases must exercise pitch 60 on the right hand")

    def test_one_and_multiple_bar_boundary_ties_are_exact(self):
        expected = {
            "tie-one-bar": (["start", "end"], [1920]),
            "tie-many-bars": (["start", "middle", "middle", "end"], [1920, 3840, 5760]),
        }
        for case_id, (roles, boundaries) in expected.items():
            document = load(case_id)
            grouped = defaultdict(list)
            for note in document["notes"]:
                grouped[note["sourceNoteId"]].append(note)
            tied_groups = [sorted(notes, key=lambda note: note["start"]) for notes in grouped.values() if len(notes) > 1]
            with self.subTest(case=case_id):
                self.assertEqual(len(tied_groups), 1)
                tied = tied_groups[0]
                self.assertEqual([note["tieSegment"] for note in tied], roles)
                self.assertEqual([note["start"] for note in tied[1:]], boundaries)


if __name__ == "__main__":
    unittest.main()
