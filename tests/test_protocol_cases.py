import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from midi_notation.validation import validate_document, validate_protocol_summary
from midi_notation.run_protocol import _verify_case_hashes


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "protocol" / "v1" / "cases.json"


class TestProtocolCases(unittest.TestCase):
    def run_cli(self, *arguments):
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONPATH"] = str(ROOT / "src")
        return subprocess.run(
            [sys.executable, "-m", "midi_notation.run_protocol", *map(str, arguments)],
            cwd=ROOT,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
            timeout=180,
        )

    def test_all_cases_match_and_generate_expected_pdfs(self):
        lilypond = os.environ.get("LILYPOND_BIN")
        if not lilypond:
            self.skipTest("set LILYPOND_BIN for the protocol-v1 integration test")
        manifest = json.loads(CASES.read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["cases"]), 12)

        with tempfile.TemporaryDirectory() as temporary:
            artifacts = Path(temporary) / "artifacts"
            stale_score = artifacts / "ambiguous-short" / "score.pdf"
            stale_score.parent.mkdir(parents=True)
            stale_score.write_bytes(b"stale")
            completed = self.run_cli(
                "--cases",
                CASES,
                "--artifacts",
                artifacts,
                "--lilypond",
                lilypond,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)

            valid_pdfs = 0
            skipped = []
            for case in manifest["cases"]:
                case_id = case["id"]
                case_dir = artifacts / case_id
                source_input = ROOT / case["fixturePath"]
                source_expected = ROOT / case["expectedPath"]
                self.assertEqual((case_dir / "input.mid").read_bytes(), source_input.read_bytes())
                self.assertEqual((case_dir / "expected.json").read_bytes(), source_expected.read_bytes())

                expected = json.loads((case_dir / "expected.json").read_text(encoding="utf-8"))
                actual = json.loads((case_dir / "actual.json").read_text(encoding="utf-8"))
                validate_document(actual)
                self.assertEqual(actual, expected, case_id)

                result = json.loads((case_dir / "result.json").read_text(encoding="utf-8"))
                self.assertTrue(result["passed"], case_id)
                pdf = json.loads((case_dir / "pdf.json").read_text(encoding="utf-8"))
                run = json.loads((case_dir / "run.json").read_text(encoding="utf-8"))
                self.assertEqual(run, pdf)
                if case_id == "ambiguous-short":
                    self.assertTrue(result["pdfSkipped"])
                    self.assertTrue(pdf["pdfSkipped"])
                    skipped.append(case_id)
                else:
                    self.assertFalse(result["pdfSkipped"])
                    self.assertFalse(pdf["pdfSkipped"])
                    self.assertTrue(pdf["technicalValid"], (case_id, pdf))
                    self.assertEqual(pdf["signature"], "%PDF-")
                    self.assertGreaterEqual(pdf["pageCount"], 1)
                    self.assertTrue(Path(pdf["pdfPath"]).is_file())
                    valid_pdfs += 1

            self.assertEqual(valid_pdfs, 11)
            self.assertEqual(skipped, ["ambiguous-short"])
            self.assertFalse(stale_score.exists())
            summary = json.loads((artifacts / "summary.json").read_text(encoding="utf-8"))
            validate_protocol_summary(summary)
            self.assertEqual(summary, {"N": 12, "passed": 12, "failures": []})
            pdf_summary = json.loads((artifacts / "pdf-summary.json").read_text(encoding="utf-8"))
            self.assertEqual(pdf_summary["generated"], 11)
            self.assertEqual(pdf_summary["passed"], 11)
            self.assertEqual(pdf_summary["skipped"], ["ambiguous-short"])
            run = json.loads((artifacts / "protocol-run.json").read_text(encoding="utf-8"))
            self.assertEqual(run["runner"], "python -m midi_notation.run_protocol")
            for key in ("generatedAt", "python", "sourceTreeSha256", "casesSha256", "configSha256", "summarySha256", "pdfSummarySha256"):
                self.assertTrue(run[key], key)

            failed = self.run_cli(
                "--cases",
                CASES,
                "--artifacts",
                artifacts,
                "--lilypond",
                artifacts / "missing-lilypond",
            )
            self.assertEqual(failed.returncode, 1, failed.stderr + failed.stdout)
            failed_case = artifacts / "meter-44"
            self.assertFalse((failed_case / "run.json").exists())
            self.assertFalse((failed_case / "pdf.json").exists())
            self.assertFalse((failed_case / "score.pdf").exists())

    def test_manifest_hash_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture = root / "fixture.mid"
            expected = root / "expected.json"
            fixture.write_bytes(b"fixture")
            expected.write_text("{}\n", encoding="utf-8")
            case = {
                "id": "changed-case",
                "fixturePath": "fixture.mid",
                "fixtureSha256": "0" * 64,
                "expectedPath": "expected.json",
                "expectedSha256": "0" * 64,
            }
            with self.assertRaisesRegex(ValueError, "fixturePath SHA-256 mismatch"):
                _verify_case_hashes(root, case)


if __name__ == "__main__":
    unittest.main()
