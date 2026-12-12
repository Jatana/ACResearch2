import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import importlib.util


ROOT = Path(__file__).resolve().parents[1]


def load_generator_module():
    path = ROOT / "tools" / "generate_cases.py"
    spec = importlib.util.spec_from_file_location("protocol_case_generator", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class TestProtocolFixtures(unittest.TestCase):
    def test_approved_fixture_hashes_and_event_order(self):
        completed = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "generate_cases.py")],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_manifest_has_exact_protocol_ids(self):
        manifest = json.loads((ROOT / "protocol" / "v1" / "cases.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["cases"]), 12)
        self.assertTrue(all(item["required"] is True for item in manifest["cases"]))
        self.assertEqual(
            manifest["expectedApprovalsPath"],
            "protocol/v1/expected-approvals.json",
        )

    def test_update_cannot_rewrite_manually_approved_expected_json(self):
        generator = load_generator_module()
        source_hashes = {
            path.name: generator.sha256(path)
            for path in generator.EXPECTED.glob("*.json")
        }
        self.assertNotIn("convert_midi", (ROOT / "tools" / "generate_cases.py").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temporary:
            temporary_root = Path(temporary)
            fixtures = temporary_root / "protocol" / "v1" / "fixtures"
            expected = temporary_root / "protocol" / "v1" / "expected"
            expected.mkdir(parents=True)
            for path in generator.EXPECTED.glob("*.json"):
                (expected / path.name).write_bytes(path.read_bytes())
            approvals = temporary_root / "protocol" / "v1" / "expected-approvals.json"
            approvals.write_bytes(generator.APPROVALS_PATH.read_bytes())
            cases = temporary_root / "protocol" / "v1" / "cases.json"
            with (
                patch.object(generator, "ROOT", temporary_root),
                patch.object(generator, "FIXTURES", fixtures),
                patch.object(generator, "EXPECTED", expected),
                patch.object(generator, "APPROVALS_PATH", approvals),
                patch.object(generator, "CASES_PATH", cases),
            ):
                generator.update()
            self.assertEqual(
                {
                    path.name: generator.sha256(path)
                    for path in expected.glob("*.json")
                },
                source_hashes,
            )


if __name__ == "__main__":
    unittest.main()
