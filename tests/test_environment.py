import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class TestEnvironment(unittest.TestCase):
    def test_pinned_versions_and_bootstrap_inputs(self):
        environment = json.loads((ROOT / "protocol/v1/environment.json").read_text())
        self.assertEqual(environment["python"]["required"], "3.13.18")
        self.assertEqual(environment["lilypond"]["version"], "2.26.0")
        self.assertNotIn("chromium", environment)
        self.assertNotIn("editorHtml", environment)
        requirements = (ROOT / "requirements-v1.txt").read_text()
        for requirement in ("mido==1.3.3", "jsonschema==4.26.0", "pypdf==7.3.0"):
            self.assertIn(requirement, requirements)
        self.assertNotIn("playwright==", requirements)
        self.assertIn("--hash=sha256:", requirements)
        self.assertTrue((ROOT / "scripts/bootstrap-v1.sh").is_file())


if __name__ == "__main__":
    unittest.main()
