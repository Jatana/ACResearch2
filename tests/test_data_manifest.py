import hashlib
import json
from pathlib import Path, PurePosixPath
import unittest


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "data" / "manifest.json"
LICENSE = "CC BY-NC-SA 4.0"
ASAP_FIELDS = {
    "performance_beats",
    "performance_downbeats",
    "performance_beats_type",
    "perf_time_signatures",
}


def sha256_path(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class TestDataManifest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not MANIFEST_PATH.is_file():
            raise AssertionError("data/manifest.json is missing; run scripts/prepare-data-v1.sh")
        cls.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        cls.data_root = ROOT / cls.manifest["preparedDataRoot"]
        if not cls.data_root.is_dir():
            raise AssertionError(
                f"prepared data root {cls.data_root} is missing; run scripts/prepare-data-v1.sh"
            )
        cls.entries = cls.manifest["entries"]
        cls.asap = [entry for entry in cls.entries if entry["source"] == "ASAP"]
        cls.maestro = [entry for entry in cls.entries if entry["source"] == "MAESTRO"]

    def resolve_data_path(self, relative):
        posix = PurePosixPath(relative)
        self.assertFalse(posix.is_absolute(), relative)
        self.assertNotIn("..", posix.parts, relative)
        resolved = (self.data_root / Path(*posix.parts)).resolve()
        self.assertTrue(resolved.is_relative_to(self.data_root.resolve()), relative)
        return resolved

    def test_exact_counts_versions_licenses_and_split(self):
        self.assertEqual(len(self.asap), 1067)
        self.assertEqual(len(self.maestro), 177)
        self.assertEqual(len(self.entries), 1244)
        self.assertEqual(self.manifest["counts"], {"ASAP": 1067, "MAESTRO": 177, "total": 1244})
        self.assertEqual({entry["version"] for entry in self.asap}, {"1.2"})
        self.assertEqual({entry["version"] for entry in self.maestro}, {"3.0.0"})
        self.assertEqual({entry["license"] for entry in self.entries}, {LICENSE})
        self.assertEqual({entry["split"] for entry in self.maestro}, {"test"})

    def test_ids_are_unique_prefixed_and_disjoint(self):
        ids = [entry["id"] for entry in self.entries]
        self.assertEqual(len(ids), len(set(ids)))
        asap_ids = {entry["id"] for entry in self.asap}
        maestro_ids = {entry["id"] for entry in self.maestro}
        self.assertTrue(all(identifier.startswith("asap-") for identifier in asap_ids))
        self.assertTrue(all(identifier.startswith("maestro-") for identifier in maestro_ids))
        self.assertTrue(asap_ids.isdisjoint(maestro_ids))

    def test_all_paths_exist_and_every_used_file_matches_sha256(self):
        references = []
        for entry in self.asap:
            references.extend((entry["midi"], entry["annotationTsv"]))
            references.extend(entry["annotations"].values())
        for entry in self.maestro:
            references.append(entry["midi"])
            expected_output_path = (PurePosixPath("maestro-v3.0.0") / entry["canonicalMidiPath"]).as_posix()
            self.assertEqual(entry["midi"]["path"], expected_output_path)
        for source in self.manifest["sources"].values():
            references.append(source["metadata"])
            if "annotationIndex" in source:
                references.append(source["annotationIndex"])

        expected_by_path = {}
        for reference in references:
            path = self.resolve_data_path(reference["path"])
            self.assertTrue(path.is_file(), reference["path"])
            previous = expected_by_path.setdefault(reference["path"], reference["sha256"])
            self.assertEqual(previous, reference["sha256"])
        for relative, expected_sha256 in expected_by_path.items():
            with self.subTest(path=relative):
                self.assertEqual(sha256_path(self.resolve_data_path(relative)), expected_sha256)

    def test_asap_has_all_four_official_annotation_fields(self):
        self.assertEqual(
            set(self.manifest["sources"]["ASAP"]["annotationStructure"]["fields"]),
            ASAP_FIELDS,
        )
        index_reference = self.manifest["sources"]["ASAP"]["annotationIndex"]
        annotations = json.loads(
            self.resolve_data_path(index_reference["path"]).read_text(encoding="utf-8")
        )
        self.assertEqual(len(annotations), 1067)
        for entry in self.asap:
            self.assertEqual(set(entry["annotations"]), ASAP_FIELDS)
            records = {reference["record"] for reference in entry["annotations"].values()}
            self.assertEqual(len(records), 1)
            record_name = records.pop()
            self.assertIn(record_name, annotations)
            for field, reference in entry["annotations"].items():
                self.assertEqual(reference["field"], field)
                self.assertEqual(reference["path"], index_reference["path"])
                self.assertEqual(reference["sha256"], index_reference["sha256"])
                self.assertIn(field, annotations[record_name])

    def test_official_download_hashes_are_pinned(self):
        expected = {
            "asap-v1.2.tar.gz": "9cf1cc3e30c7b0025343e4b679820bf9b392319eeeba67077493bb9c27453ed9",
            "maestro-v3.0.0-midi.zip": "70470ee253295c8d2c71e6d9d4a815189e35c89624b76d22fce5a019d5dde12c",
            "maestro-v3.0.0.json": "f587488423d7c0abd0858ac6f1a2a0ea0482e85519eee774a90eb3feb6bd1e04",
        }
        downloads = [
            download
            for source in self.manifest["sources"].values()
            for download in source["downloads"]
        ]
        self.assertEqual({Path(item["cachePath"]).name: item["sha256"] for item in downloads}, expected)
        for item in downloads:
            path = ROOT / item["cachePath"]
            self.assertTrue(path.is_file(), item["cachePath"])
            self.assertEqual(path.stat().st_size, item["bytes"])
            self.assertEqual(sha256_path(path), item["sha256"])

    def test_unverified_local_source_is_only_in_exclusions(self):
        forbidden_id = "2bu8fcFHn24"
        serialized_entries = json.dumps(self.entries, ensure_ascii=False)
        self.assertNotIn(forbidden_id, serialized_entries)
        self.assertEqual({entry["source"] for entry in self.entries}, {"ASAP", "MAESTRO"})
        for entry in self.entries:
            midi_path = PurePosixPath(entry["midi"]["path"])
            self.assertIn(midi_path.suffix.lower(), {".mid", ".midi"})
            self.assertNotIn(midi_path.suffix.lower(), {".mp3", ".wav", ".flac"})
            self.assertNotIn("derived", entry["purpose"].lower())
        matching = [
            source
            for source in self.manifest["excludedSources"]
            if source["id"] == forbidden_id
        ]
        self.assertEqual(
            matching,
            [
                {
                    "id": "2bu8fcFHn24",
                    "excluded": True,
                    "reason": "unverified_provenance_and_rights",
                }
            ],
        )

        allowed_ids = {entry["id"] for entry in self.entries}
        recorded_ids = set()
        for corpus in ("asap", "maestro"):
            corpus_root = ROOT / "artifacts" / "v1" / corpus
            self.assertTrue(corpus_root.is_dir(), corpus_root)
            for run_path in corpus_root.glob("*/run.json"):
                run = json.loads(run_path.read_text(encoding="utf-8"))
                recorded_ids.add(run["id"])
                self.assertNotIn(forbidden_id, json.dumps(run, ensure_ascii=False))
        self.assertEqual(recorded_ids, allowed_ids)


if __name__ == "__main__":
    unittest.main()
