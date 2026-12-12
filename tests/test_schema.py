import copy
import json
import math
from pathlib import Path
import re
import unittest

from midi_notation.validation import ValidationError, validate_document, validate_protocol_summary


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
EXPECTED = ROOT / "protocol" / "v1" / "expected"
SCHEMA = json.loads((ROOT / "schema" / "midi-notation-v1.schema.json").read_text(encoding="utf-8"))


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def load_expected(name):
    return json.loads((EXPECTED / name).read_text(encoding="utf-8"))


class TestSchema(unittest.TestCase):
    def assert_invalid(self, document, message=None):
        context = self.assertRaises(ValidationError)
        with context:
            validate_document(document)
        if message is not None:
            self.assertRegex(str(context.exception), re.escape(message))

    def changed(self, name, change):
        document = load_expected(name) if (EXPECTED / name).exists() else load_fixture(name)
        change(document)
        return document

    def test_all_protocol_and_additional_documents_validate(self):
        paths = sorted(EXPECTED.glob("*.json")) + [FIXTURES / "partial.json", FIXTURES / "ambiguous.json"]
        self.assertEqual(len(paths), 14)
        for path in paths:
            with self.subTest(path=path.name):
                validate_document(json.loads(path.read_text(encoding="utf-8")))

    def test_every_required_document_field(self):
        base = load_fixture("ambiguous.json")
        for field in SCHEMA["required"]:
            mutated = copy.deepcopy(base)
            del mutated[field]
            with self.subTest(field=field):
                self.assert_invalid(mutated, "schema:")

    def test_every_required_note_field(self):
        base = load_fixture("ambiguous.json")
        for field in SCHEMA["$defs"]["note"]["required"]:
            mutated = copy.deepcopy(base)
            del mutated["notes"][0][field]
            with self.subTest(field=field):
                self.assert_invalid(mutated, "schema:notes.0")

    def test_every_required_nested_field(self):
        base = load_fixture("partial.json")
        base["tonic"] = {
            "mode": "M",
            "pc": 0,
            "name": "C",
            "acc": 0,
            "loss": 0,
        }
        locations = {
            "meter": lambda document: document["meter"],
            "candidate": lambda document: document["meterSegments"][1]["candidates"][0],
            "rejectedCandidate": lambda document: document["meterSegments"][1]["rejectedCandidates"][0],
            "recognizedSegment": lambda document: document["meterSegments"][0],
            "ambiguousSegment": lambda document: document["meterSegments"][1],
            "note": lambda document: document["notes"][0],
            "tonic": lambda document: document["tonic"],
        }
        self.assertEqual(set(locations), set(SCHEMA["$defs"]))
        for definition, locate in locations.items():
            for field in SCHEMA["$defs"][definition]["required"]:
                mutated = copy.deepcopy(base)
                del locate(mutated)[field]
                with self.subTest(definition=definition, field=field):
                    self.assert_invalid(mutated, "schema:")

    def test_partial_and_ambiguous_fixtures_have_exact_unquantized_contract(self):
        cases = {
            "partial.json": {
                "status": "partial",
                "segmentStatuses": ["recognized", "ambiguous"],
                "source": (0, 120, "n-000001", "right"),
            },
            "ambiguous.json": {
                "status": "ambiguous",
                "segmentStatuses": ["ambiguous"],
                "source": (0, 240, "n-000001", "left"),
            },
        }
        for name, expected in cases.items():
            document = load_fixture(name)
            validate_document(document)
            note = document["notes"][0]
            with self.subTest(fixture=name):
                self.assertEqual(document["status"], expected["status"])
                self.assertEqual(
                    [segment["status"] for segment in document["meterSegments"]],
                    expected["segmentStatuses"],
                )
                self.assertEqual(document["barsTicks"], [])
                self.assertEqual(
                    (
                        note["sourceStartTick"],
                        note["sourceEndTick"],
                        note["sourceNoteId"],
                        note["hand"],
                    ),
                    expected["source"],
                )
                self.assertEqual(note["start"], note["sourceStartTick"])
                self.assertEqual(
                    note["dur"],
                    note["sourceEndTick"] - note["sourceStartTick"],
                )
                self.assertTrue(
                    all(
                        note[field] is None
                        for field in (
                            "quantizedStartTick",
                            "quantizedEndTick",
                            "barIndex",
                            "barOffsetTick",
                        )
                    )
                )
                self.assertEqual(note["tieSegment"], "single")

    def test_additional_properties_forbidden_at_every_nested_level(self):
        mutations = []

        document = load_fixture("partial.json")
        document["unknown"] = True
        mutations.append(("document", document))

        document = load_fixture("partial.json")
        document["notes"][0]["unknown"] = True
        mutations.append(("note", document))

        document = load_fixture("partial.json")
        document["meter"]["unknown"] = True
        mutations.append(("meter", document))

        document = load_fixture("partial.json")
        document["meterSegments"][0]["unknown"] = True
        mutations.append(("recognizedSegment", document))

        document = load_fixture("partial.json")
        document["meterSegments"][1]["unknown"] = True
        mutations.append(("ambiguousSegment", document))

        document = load_fixture("partial.json")
        document["meterSegments"][1]["candidates"][0]["unknown"] = True
        mutations.append(("candidate", document))

        document = load_fixture("partial.json")
        document["meterSegments"][1]["rejectedCandidates"][0]["unknown"] = True
        mutations.append(("rejectedCandidate", document))

        document = load_expected("meter-44.json")
        document["tonic"] = {"mode": "M", "pc": 0, "name": "C", "acc": 0, "loss": 0, "unknown": True}
        mutations.append(("tonic", document))

        for level, mutated in mutations:
            with self.subTest(level=level):
                self.assert_invalid(mutated, "schema:")

    def test_every_explicit_semantic_constraint(self):
        cases = []

        def add(label, name, message, change):
            cases.append((label, self.changed(name, change), message))

        add("meter allowed", "meter-44.json", "meter is not one of the six protocol meters", lambda d: d["meter"].update(numerator=5))
        add("bars ordered", "meter-44.json", "barsTicks must be strictly increasing", lambda d: d.update(barsTicks=[0, 3840, 1920]))
        add("bars below end", "meter-44.json", "barsTicks must be smaller than endTick", lambda d: d["barsTicks"].append(d["endTick"]))
        add("breaks ordered", "ambiguous.json", "breaks must be strictly increasing", lambda d: d.update(breaks=[2, 1]))
        add("barOffsets count", "meter-44.json", "barOffsets length must equal barsTicks length", lambda d: d.update(barOffsets=[0]))
        add("barOffsets finite", "meter-44.json", "barOffsets values must be finite", lambda d: d.update(barOffsets=[0, 0, math.inf, 0]))
        add("barShifted count", "meter-44.json", "barShifted length must equal barsTicks length", lambda d: d.update(barShifted=[False]))
        add("segments start zero", "ambiguous.json", "meterSegments must start at 0 and be strictly ordered", lambda d: d["meterSegments"][0].update(startTick=1))
        add("segments ordered", "partial.json", "meterSegments must start at 0 and be strictly ordered", lambda d: d["meterSegments"][1].update(startTick=0))
        add("segments below end", "partial.json", "meter segment starts must be smaller than endTick", lambda d: d["meterSegments"][1].update(startTick=d["endTick"]))
        add("end tick mirrors notes", "ambiguous.json", "endTick must equal the maximum sourceEndTick", lambda d: d.update(endTick=d["endTick"] + 1))
        add("segment contains onset", "partial.json", "every nonempty meter segment must contain a note onset", lambda d: d["meterSegments"][1].update(startTick=6500))
        add("segment meter allowed", "partial.json", "recognized segment meter is not allowed", lambda d: d["meterSegments"][0].update(numerator=5))
        add("candidate order", "partial.json", "candidates are not in fixed meter order", lambda d: d["meterSegments"][1]["candidates"].reverse())
        add("rejected order", "ambiguous.json", "rejectedCandidates are not in fixed meter order", lambda d: d["meterSegments"][0]["rejectedCandidates"].reverse())

        def overlap(document):
            document["meterSegments"][1]["rejectedCandidates"][0].update(numerator=2, denominator=4)

        add("candidate overlap", "partial.json", "a meter cannot be both candidate and rejected", overlap)
        add("all meters accounted", "ambiguous.json", "ambiguous segment must account for all six meters", lambda d: d["meterSegments"][0]["rejectedCandidates"].pop())
        add("candidate weighted error", "partial.json", "candidate totalError does not match the configured weights", lambda d: d["meterSegments"][1]["candidates"][0].update(totalError=0.4))
        add("candidate onset count", "partial.json", "candidate uniqueOnsets does not match the segment", lambda d: d["meterSegments"][1]["candidates"][0].update(uniqueOnsets=3))
        add("candidate phase", "partial.json", "noninitial candidate phaseTick must equal startTick", lambda d: d["meterSegments"][1]["candidates"][0].update(phaseTick=4560))
        add("candidate full bars", "partial.json", "candidate fullBars does not match phase and segment end", lambda d: d["meterSegments"][1]["candidates"][0].update(fullBars=2))
        add("rejected onset count", "partial.json", "rejected candidate uniqueOnsets does not match the segment", lambda d: d["meterSegments"][1]["rejectedCandidates"][0].update(uniqueOnsets=3))
        add("rejected full bars", "partial.json", "rejected candidate fullBars is not the phase maximum", lambda d: d["meterSegments"][1]["rejectedCandidates"][0].update(fullBars=0))
        add("rejected reason", "partial.json", "rejected candidate reason does not match protocol minimums", lambda d: d["meterSegments"][1]["rejectedCandidates"][0].update(reason="insufficient_onsets"))
        add("document status", "ambiguous.json", "document status does not match meterSegments", lambda d: d.update(status="recognized"))
        add("top meter mirror", "meter-44.json", "top-level meter fields must mirror the first segment", lambda d: d["meter"].update(numerator=3))
        add("top confidence mirror", "meter-44.json", "top-level meter fields must mirror the first segment", lambda d: d.update(meterConfidence=0.5))
        add("ambiguous meter null", "ambiguous.json", "an ambiguous first segment requires null meter and zero confidence", lambda d: d.update(meter={"numerator": 2, "denominator": 4}))
        add("ambiguous confidence zero", "ambiguous.json", "an ambiguous first segment requires null meter and zero confidence", lambda d: d.update(meterConfidence=0.5))
        add("recognized first bar", "meter-44.json", "recognized document barsTicks must begin with 0", lambda d: d["barsTicks"].pop(0))
        add("unrecognized no bars", "partial.json", "partial and ambiguous documents require barsTicks []", lambda d: d.update(barsTicks=[0]))
        add("source bounds", "ambiguous.json", "sourceEndTick must be greater than sourceStartTick", lambda d: d["notes"][0].update(sourceStartTick=1, sourceEndTick=1))
        add("unrecognized timing", "ambiguous.json", "unrecognized documents must preserve source timing", lambda d: d["notes"][0].update(start=1))
        add("unrecognized null fields", "ambiguous.json", "unrecognized documents require four null quantization fields", lambda d: d["notes"][0].update(barIndex=0))
        add("unrecognized single", "ambiguous.json", "unrecognized documents require single notes", lambda d: d["notes"][0].update(tieSegment="start"))
        add("recognized fields non-null", "meter-44.json", "recognized document quantization fields may not be null", lambda d: d["notes"][0].update(quantizedStartTick=None))
        add("quantized boundary", "meter-44.json", "invalid quantized note boundary", lambda d: d["notes"][0].update(quantizedEndTick=d["notes"][0]["quantizedStartTick"]))
        add("quantized mirrors", "meter-44.json", "start/dur must mirror quantized boundaries", lambda d: d["notes"][0].update(start=d["notes"][0]["start"] + 1))

        def change_one_source_bound(document):
            tied = [note for note in document["notes"] if note["tieSegment"] in {"start", "end"}]
            tied[0]["sourceEndTick"] += 1

        def change_one_tied_hand(document):
            tied = [note for note in document["notes"] if note["tieSegment"] in {"start", "end"}]
            tied[0]["hand"] = "left"

        def invalidate_tie_sequence(document):
            next(note for note in document["notes"] if note["tieSegment"] == "end")["tieSegment"] = "middle"

        add("source bounds preserved", "tie-one-bar.json", "does not preserve source bounds and hand", change_one_source_bound)
        add("source hand preserved", "tie-one-bar.json", "does not preserve source bounds and hand", change_one_tied_hand)
        add("unsplit role", "meter-44.json", "an unsplit note must have role single", lambda d: d["notes"][0].update(tieSegment="start"))
        add("tie roles", "tie-one-bar.json", "tie segment role sequence is invalid", invalidate_tie_sequence)

        self.assertEqual(len(cases), 42)
        for label, document, message in cases:
            with self.subTest(constraint=label):
                self.assert_invalid(document, message)


class TestProtocolSummarySchema(unittest.TestCase):
    def assert_summary_invalid(self, summary):
        with self.assertRaises(ValidationError):
            validate_protocol_summary(summary)

    def test_positive_bounds_and_failure_shape(self):
        validate_protocol_summary({"N": 12, "passed": 12, "failures": []})
        validate_protocol_summary(
            {
                "N": 12,
                "passed": 0,
                "failures": [
                    {
                        "case": "meter-44",
                        "check": "canonical-json",
                        "expected": {"value": 1},
                        "actual": None,
                        "message": "values differ",
                    }
                ],
            }
        )

    def test_required_fields_and_bounds(self):
        base = {"N": 12, "passed": 11, "failures": []}
        for field in tuple(base):
            mutated = copy.deepcopy(base)
            del mutated[field]
            with self.subTest(field=field):
                self.assert_summary_invalid(mutated)
        for value in (-1, 13, 1.5):
            with self.subTest(passed=value):
                self.assert_summary_invalid({**base, "passed": value})
        self.assert_summary_invalid({**base, "N": 11})
        self.assert_summary_invalid({**base, "unknown": True})

    def test_every_failure_field_is_required_and_closed(self):
        failure = {"case": "pickup", "check": "pdf-technical", "expected": True, "actual": False, "message": "invalid PDF"}
        for field in tuple(failure):
            mutated = copy.deepcopy(failure)
            del mutated[field]
            with self.subTest(field=field):
                self.assert_summary_invalid({"N": 12, "passed": 11, "failures": [mutated]})
        self.assert_summary_invalid({"N": 12, "passed": 11, "failures": [{**failure, "unknown": True}]})
        self.assert_summary_invalid({"N": 12, "passed": 11, "failures": [{**failure, "case": ""}]})
        self.assert_summary_invalid({"N": 12, "passed": 11, "failures": [{**failure, "check": ""}]})
        self.assert_summary_invalid({"N": 12, "passed": 11, "failures": [{**failure, "message": ""}]})


if __name__ == "__main__":
    unittest.main()
