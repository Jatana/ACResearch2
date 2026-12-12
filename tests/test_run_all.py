import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from midi_notation.run_all import run_all


ROOT = Path(__file__).resolve().parents[1]


def successful_results():
    return (
        {"N": 12, "passed": 12, "failures": []},
        {
            "attempted": 1067,
            "outcomes": {
                "recognized": 1067,
                "partial": 0,
                "ambiguous": 0,
                "failed": 0,
            },
        },
        {
            "attempted": 177,
            "successful": 177,
            "recognized": 177,
            "partial": 0,
            "ambiguous": 0,
            "failed": 0,
        },
    )


class TestRunAll(unittest.TestCase):
    @patch("midi_notation.run_all.run_maestro")
    @patch("midi_notation.run_all.run_asap")
    @patch("midi_notation.run_all.run_protocol")
    def test_summary_has_no_editor_stage(self, protocol, asap, maestro):
        protocol.return_value, asap.return_value, maestro.return_value = (
            successful_results()
        )

        with tempfile.TemporaryDirectory() as temporary:
            artifacts = Path(temporary)
            result, exit_code = run_all(
                Path("config.json"),
                Path("cases.json"),
                Path("manifest.json"),
                artifacts,
                "lilypond",
                1.0,
            )

        self.assertEqual(exit_code, 0)
        self.assertNotIn("editorRoundtrip", result)
        self.assertEqual(result["protocol"], {"N": 12, "passed": 12})
        self.assertEqual(
            result["summaryPaths"],
            [
                str(artifacts / "summary.json"),
                str(artifacts / "asap-summary.json"),
                str(artifacts / "maestro-summary.json"),
            ],
        )

    @patch("midi_notation.run_all.run_maestro")
    @patch("midi_notation.run_all.run_asap")
    @patch("midi_notation.run_all.run_protocol")
    def test_each_mandatory_failure_returns_nonzero(self, protocol, asap, maestro):
        base_protocol, base_asap, base_maestro = successful_results()
        failures = (
            ({**base_protocol, "passed": 11}, base_asap, base_maestro),
            (
                base_protocol,
                {
                    **base_asap,
                    "outcomes": {**base_asap["outcomes"], "recognized": 1066, "failed": 1},
                },
                base_maestro,
            ),
            (
                base_protocol,
                base_asap,
                {**base_maestro, "successful": 176, "recognized": 176, "failed": 1},
            ),
        )
        for index, values in enumerate(failures):
            protocol.return_value, asap.return_value, maestro.return_value = values
            with self.subTest(failure=index), tempfile.TemporaryDirectory() as temporary:
                _, exit_code = run_all(
                    Path("config.json"),
                    Path("cases.json"),
                    Path("manifest.json"),
                    Path(temporary),
                    "lilypond",
                    1.0,
                )
                self.assertEqual(exit_code, 1)

    def test_recorded_full_run_has_three_summaries_and_eleven_pdfs(self):
        artifacts = ROOT / "artifacts" / "v1"
        summaries = [
            artifacts / "summary.json",
            artifacts / "asap-summary.json",
            artifacts / "maestro-summary.json",
        ]
        self.assertTrue(all(path.is_file() for path in summaries))
        protocol = json.loads(summaries[0].read_text(encoding="utf-8"))
        asap = json.loads(summaries[1].read_text(encoding="utf-8"))
        maestro = json.loads(summaries[2].read_text(encoding="utf-8"))
        self.assertEqual((protocol["N"], protocol["passed"]), (12, 12))
        self.assertEqual(asap["attempted"], 1067)
        self.assertEqual(maestro["attempted"], 177)
        pdfs = sorted(artifacts.glob("*/score.pdf"))
        self.assertEqual(len(pdfs), 11)
        self.assertTrue(all(path.read_bytes().startswith(b"%PDF-") for path in pdfs))


if __name__ == "__main__":
    unittest.main()
