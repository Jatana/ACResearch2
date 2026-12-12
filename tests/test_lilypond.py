import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

from midi_notation.lilypond import (
    LilyPondError,
    compile_pdf,
    parse_score_inventory,
    render_score,
    validate_score,
    write_score_artifacts,
)


ROOT = Path(__file__).resolve().parents[1]


class TestLilyPond(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifest = json.loads((ROOT / "protocol/v1/cases.json").read_text(encoding="utf-8"))
        cls.recognized = []
        for case in manifest["cases"]:
            document = json.loads((ROOT / case["expectedPath"]).read_text(encoding="utf-8"))
            if document["status"] == "recognized":
                cls.recognized.append((case["id"], document))

    def test_all_recognized_cases_have_exact_score_inventory(self):
        self.assertEqual(len(self.recognized), 11)
        for case_id, document in self.recognized:
            with self.subTest(case=case_id):
                source = render_score(document, title=case_id)
                inventory = validate_score(document, source)
                self.assertEqual(len(inventory), len(document["notes"]))
                self.assertIn("\\new PianoStaff", source)
                self.assertIn('\\new Staff = "right"', source)
                self.assertIn('\\new Staff = "left"', source)

    def test_midi_59_60_go_to_different_staves(self):
        document = copy.deepcopy(self.recognized[0][1])
        first = document["notes"][0]
        second = document["notes"][1]
        first.update({"p": 59, "hand": "left"})
        second.update({"p": 60, "hand": "right"})
        source = render_score(document)
        inventory = parse_score_inventory(source, document["ppq"])
        by_id = {item["sourceNoteId"]: item for item in inventory}
        self.assertEqual(by_id[first["sourceNoteId"]]["staff"], "left")
        self.assertEqual(by_id[second["sourceNoteId"]]["staff"], "right")

    def test_tie_constructions_are_parsed_not_trusted(self):
        document = json.loads((ROOT / "protocol/v1/expected/tie-many-bars.json").read_text(encoding="utf-8"))
        source = render_score(document)
        altered = source.replace("c16 ~", "c16", 1)
        with self.assertRaisesRegex(LilyPondError, "tie construction is invalid"):
            validate_score(document, altered)

    def test_comment_must_match_actual_pitch_duration_staff_and_bar(self):
        case_id, document = self.recognized[0]
        source = render_score(document, title=case_id)
        altered_pitch = source.replace("c'8", "cis'8", 1)
        with self.assertRaisesRegex(LilyPondError, "score inventory differs"):
            validate_score(document, altered_pitch)
        altered_bar = source.replace("barIndex=0", "barIndex=1", 1)
        with self.assertRaisesRegex(LilyPondError, "barIndex disagrees"):
            validate_score(document, altered_bar)

    def test_ambiguous_document_cannot_create_score(self):
        document = json.loads((ROOT / "protocol/v1/expected/ambiguous-short.json").read_text(encoding="utf-8"))
        with self.assertRaisesRegex(LilyPondError, "recognized document"):
            render_score(document)

    @unittest.skipUnless(os.environ.get("LILYPOND_BIN"), "set LILYPOND_BIN for the integration test")
    def test_lilypond_creates_a_technically_valid_pdf(self):
        case_id, document = self.recognized[0]
        with tempfile.TemporaryDirectory() as temporary:
            score_path, _ = write_score_artifacts(document, temporary, case_id)
            result = compile_pdf(score_path, lilypond=os.environ["LILYPOND_BIN"])
        self.assertTrue(result["technicalValid"], result)
        self.assertEqual(result["exitCode"], 0)
        self.assertEqual(result["signature"], "%PDF-")
        self.assertGreater(result["sizeBytes"], 0)
        self.assertGreaterEqual(result["pageCount"], 1)


if __name__ == "__main__":
    unittest.main()
