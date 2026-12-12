#!/usr/bin/env python3
"""Run the integrity-gated complex-MIDI PDF experiment."""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import struct
import sys
from typing import Any, Iterable
import zipfile
import zlib


ROOT = Path(__file__).resolve().parents[1]
SUPPORTED_METERS = ((2, 4), (3, 4), (4, 4), (6, 8), (9, 8), (12, 8))
CASE_NAMES = (
    "polyphonic-metadata.mid",
    "meter-change.mid",
    "ambiguous-syncopated.mid",
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    content = json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return sha256_bytes(content)


def stable_id(canonical_path: str) -> str:
    return "maestro-" + hashlib.sha256(canonical_path.encode("utf-8")).hexdigest()[:24]


def useful_files(path: Path) -> Iterable[Path]:
    if path.is_file():
        yield path
        return
    for child in sorted(path.rglob("*")):
        if not child.is_file():
            continue
        if "__pycache__" in child.parts or child.suffix == ".pyc" or child.name == ".DS_Store":
            continue
        yield child


def aggregate_sha256(paths: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        resolved = path.resolve()
        if not resolved.exists():
            raise FileNotFoundError(resolved)
        for child in useful_files(resolved):
            label = str(resolved) if resolved.is_file() else str(child.relative_to(resolved))
            digest.update(label.encode("utf-8"))
            digest.update(b"\0")
            digest.update(child.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


def source_tree_sha256() -> str:
    source_root = ROOT / "src" / "midi_notation"
    digest = hashlib.sha256()
    for path in sorted(source_root.glob("*.py")):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def maestro_record(metadata: dict[str, Any], index: int) -> dict[str, Any]:
    columns = [value for value in metadata.values() if isinstance(value, (list, dict))]
    lengths = {len(value) for value in columns}
    if len(lengths) != 1 or not lengths or index < 0 or index >= next(iter(lengths)):
        raise ValueError("MAESTRO metadata columns are inconsistent or index is invalid")
    record = {}
    for key, value in metadata.items():
        if isinstance(value, list):
            record[key] = value[index]
        elif isinstance(value, dict):
            record[key] = value[str(index)]
    return record


def canonical_midi_path(record: dict[str, Any]) -> str:
    value = record.get("midi_filename")
    if not isinstance(value, str):
        raise ValueError("MAESTRO record has no midi_filename")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError("MAESTRO midi_filename is unsafe")
    return path.as_posix()


def scan_previous(path: Path, needles: tuple[str, ...]) -> bool:
    if not path.exists():
        return False
    files = [path] if path.is_file() else [item for item in path.rglob("*") if item.is_file()]
    for item in files:
        if item.name == ".DS_Store" or item.suffix.lower() in {".mid", ".midi", ".pdf", ".png"}:
            continue
        try:
            content = item.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if any(needle in content for needle in needles):
            return True
    return False


def preflight(args: argparse.Namespace) -> int:
    checks: dict[str, Any] = {
        "metadataSha256Matches": sha256_path(args.maestro_metadata) == args.maestro_metadata_sha256,
        "archiveSha256Matches": sha256_path(args.maestro_archive) == args.maestro_archive_sha256,
    }
    metadata = read_json(args.maestro_metadata)
    record = maestro_record(metadata, args.maestro_record_index)
    canonical_path = canonical_midi_path(record)
    computed_id = stable_id(canonical_path)
    splits = metadata.get("split")
    if not isinstance(splits, (list, dict)):
        raise ValueError("MAESTRO metadata has no split column")
    split_items = enumerate(splits) if isinstance(splits, list) else sorted(
        ((int(key), value) for key, value in splits.items()), key=lambda item: item[0]
    )
    first_validation = next((index for index, value in split_items if value == "validation"), None)
    checks.update(
        {
            "recordIndex": args.maestro_record_index,
            "recordIsFirstValidation": first_validation == args.maestro_record_index and record.get("split") == "validation",
            "computedId": computed_id,
            "computedIdMatches": computed_id == args.maestro_id,
        }
    )
    member_name = (PurePosixPath("maestro-v3.0.0") / canonical_path).as_posix()
    with zipfile.ZipFile(args.maestro_archive) as archive:
        checks["archiveMemberListed"] = member_name in archive.namelist()
    checks["absentFromPriorManifest"] = not scan_previous(
        args.prior_manifest, (computed_id, canonical_path, member_name)
    )
    checks["absentFromPriorArtifacts"] = not scan_previous(
        args.prior_artifacts, (computed_id, canonical_path, member_name)
    )
    required = [value for key, value in checks.items() if key.endswith(("Matches", "Validation", "Listed", "Manifest", "Artifacts"))]
    result = {
        "schemaVersion": "1.0",
        "generatedAt": now(),
        **checks,
        "passed": bool(required) and all(required),
        "selectedMemberRead": False,
    }
    write_json(args.output, result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["passed"] else 1


def baseline_snapshot(args: argparse.Namespace) -> int:
    actual_source = source_tree_sha256()
    actual_requirements = sha256_path(args.requirements)
    if actual_source != args.published_source_tree_sha256:
        raise ValueError(
            f"published source tree mismatch: expected {args.published_source_tree_sha256}, got {actual_source}"
        )
    if actual_requirements != args.requirements_sha256:
        raise ValueError(
            f"requirements mismatch: expected {args.requirements_sha256}, got {actual_requirements}"
        )
    implementation_paths = [path.resolve() for path in args.implementation_paths]
    audit_paths = [path.resolve() for path in args.audit_paths]
    result = {
        "schemaVersion": "1.0",
        "generatedAt": now(),
        "publishedSourceTreeSha256": args.published_source_tree_sha256,
        "sourceTreeSha256": actual_source,
        "requirementsSha256": actual_requirements,
        "implementationPaths": [str(path) for path in implementation_paths],
        "baselineImplementationSha256": aggregate_sha256(implementation_paths),
        "configurationSha256": aggregate_sha256(
            [ROOT / "protocol" / "v1" / "config.json", ROOT / "protocol" / "v1" / "cases.json"]
        ),
        "lilypondSha256": sha256_path(implementation_paths[-1]),
        "audit": {str(path): aggregate_sha256([path]) for path in audit_paths},
        "passed": True,
    }
    write_json(args.output, result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def case_paths(cases_dir: Path) -> list[Path]:
    paths = [cases_dir / name for name in CASE_NAMES]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"missing control cases: {missing}")
    return paths


def run_baseline(args: argparse.Namespace) -> int:
    from midi_notation.converter import convert_midi
    from midi_notation.lilypond import LilyPondError, compile_pdf, write_score_artifacts

    results = []
    output_root = args.artifacts / "baseline"
    for path in case_paths(args.cases):
        case_dir = output_root / path.stem
        case_dir.mkdir(parents=True, exist_ok=True)
        document = convert_midi(path)
        result: dict[str, Any] = {
            "id": path.stem,
            "sourceSha256": sha256_path(path),
            "documentStatus": document["status"],
            "pdfSuccess": 0,
        }
        try:
            score_path, _ = write_score_artifacts(document, case_dir, path.stem)
            technical = compile_pdf(score_path, lilypond=args.lilypond)
            result.update(technical)
            result["pdfSuccess"] = int(bool(technical["technicalValid"]))
            result["reason"] = None if result["pdfSuccess"] else "technical PDF checks failed"
        except (LilyPondError, ValueError, OSError) as exc:
            result["reason"] = f"{type(exc).__name__}: {exc}"
        results.append(result)
    output = {"schemaVersion": "1.0", "generatedAt": now(), "cases": results}
    write_json(args.artifacts / "baseline.json", output)
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


def source_note_checks(source_notes: list[Any], export_document: dict[str, Any]) -> dict[str, Any]:
    expected = {note.sourceNoteId: note for note in source_notes}
    grouped: dict[str, list[dict[str, Any]]] = {}
    mismatches: list[str] = []
    for segment in export_document["notes"]:
        grouped.setdefault(segment["sourceNoteId"], []).append(segment)
    extra = sorted(set(grouped) - set(expected))
    if extra:
        mismatches.append(f"extra source ids: {extra}")
    matched = 0
    for source_id, note in expected.items():
        segments = sorted(grouped.get(source_id, []), key=lambda item: item["start"])
        if not segments:
            mismatches.append(f"missing {source_id}")
            continue
        roles = (
            ["single"]
            if len(segments) == 1
            else ["start", *(["middle"] * (len(segments) - 2)), "end"]
        )
        expected_hand = "right" if note.pitch >= 60 else "left"
        valid = all(
            segment["p"] == note.pitch
            and segment["sourceStartTick"] == note.sourceStartTick
            and segment["sourceEndTick"] == note.sourceEndTick
            and segment["hand"] == expected_hand
            and segment["tieSegment"] == role
            for segment, role in zip(segments, roles)
        )
        valid = valid and all(
            left["start"] + left["dur"] == right["start"]
            for left, right in zip(segments, segments[1:])
        )
        if valid:
            matched += 1
        else:
            mismatches.append(f"field or segment-chain mismatch: {source_id}")
    total = len(expected)
    return {
        "matched": matched,
        "total": total,
        "coverage": matched / total if total else 1.0,
        "mismatches": mismatches,
        "passed": matched == total and not mismatches,
    }


def run_new_case(path: Path, case_dir: Path, lilypond: Path | str) -> dict[str, Any]:
    from midi_notation.converter import convert_events
    from midi_notation.export_grid import prepare_export_document
    from midi_notation.lilypond import compile_pdf, write_score_artifacts
    from midi_notation.midi_events import pair_notes, read_midi

    ppq, events = read_midi(path)
    source_notes, _ = pair_notes(events)
    document = convert_events(ppq, events)
    before = canonical_sha256(document)
    export_document = prepare_export_document(document, events)
    after = canonical_sha256(document)
    unchanged = before == after
    note_check = source_note_checks(source_notes, export_document)
    score_path, _ = write_score_artifacts(export_document, case_dir, path.stem)
    technical = compile_pdf(score_path, lilypond=lilypond)
    passed = technical["technicalValid"] and note_check["passed"] and unchanged
    write_json(case_dir / "document.json", document)
    write_json(case_dir / "export-document.json", export_document)
    result = {
        "id": path.stem,
        "sourceSha256": sha256_path(path),
        "documentStatus": document["status"],
        "gridSource": export_document["exportGrid"]["source"],
        "preliminary": export_document["exportGrid"]["preliminary"],
        "documentSha256Before": before,
        "documentSha256After": after,
        "documentUnchanged": unchanged,
        "sourceNotes": note_check,
        **technical,
        "passed": passed,
    }
    write_json(case_dir / "result.json", result)
    return result


def run_control(args: argparse.Namespace) -> int:
    results = []
    output_root = args.artifacts / "new"
    for path in case_paths(args.cases):
        results.append(run_new_case(path, output_root / path.stem, args.lilypond))
    passed = sum(item["passed"] for item in results)
    total_notes = sum(item["sourceNotes"]["total"] for item in results)
    matched_notes = sum(item["sourceNotes"]["matched"] for item in results)
    summary = {
        "schemaVersion": "1.0",
        "generatedAt": now(),
        "passed": passed,
        "total": len(results),
        "fraction": passed / len(results),
        "matchedSourceNotes": matched_notes,
        "totalSourceNotes": total_notes,
        "sourceNoteCoverage": matched_notes / total_notes if total_notes else 1.0,
        "gateToFinal": passed == len(results),
        "cases": results,
    }
    write_json(args.artifacts / "summary.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["gateToFinal"] else 1


def record_regression(args: argparse.Namespace) -> int:
    content = args.unittest_log.read_text(encoding="utf-8")
    ran = re.search(r"Ran (\d+) tests?", content)
    if not ran:
        raise ValueError("unittest log has no completed test count")
    total = int(ran.group(1))
    skipped_match = re.search(r"skipped=(\d+)", content)
    skipped = int(skipped_match.group(1)) if skipped_match else 0
    successful = bool(re.search(r"^OK(?:\s|$)", content, re.M))
    if args.require_no_skips and skipped:
        successful = False
    protocol = read_json(args.protocol_summary)
    result = {
        "schemaVersion": "1.0",
        "generatedAt": now(),
        "passed": total if successful else 0,
        "total": total,
        "skipped": skipped,
        "unittestSuccessful": successful,
        "protocolPassed": protocol.get("passed"),
        "protocolTotal": protocol.get("N"),
        "protocolSuccessful": protocol.get("passed") == protocol.get("N") == 12,
    }
    result["gateToFinal"] = successful and skipped == 0 and result["protocolSuccessful"]
    write_json(args.output, result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["gateToFinal"] else 1


def create_contract(args: argparse.Namespace) -> int:
    snapshot = read_json(args.baseline_snapshot)
    summary = read_json(args.summary)
    regression = read_json(args.regression)
    if summary.get("passed") != summary.get("total") or summary.get("total") != 3:
        raise ValueError("control-set gate is not 3/3")
    if not regression.get("gateToFinal"):
        raise ValueError("regression gate is not complete")
    implementation_paths = [Path(value) for value in snapshot["implementationPaths"]]
    metadata = read_json(args.maestro_metadata)
    record = maestro_record(metadata, args.maestro_record_index)
    canonical_path = canonical_midi_path(record)
    computed_id = stable_id(canonical_path)
    if computed_id != args.maestro_id:
        raise ValueError("MAESTRO id does not match the fixed metadata record")
    result = {
        "schemaVersion": "1.0",
        "createdAt": now(),
        "state": "fixed",
        "attempts": 0,
        "implementationPaths": [str(path.resolve()) for path in implementation_paths],
        "implementationSha256": aggregate_sha256(implementation_paths),
        "configurationSha256": snapshot["configurationSha256"],
        "lilypondSha256": snapshot["lilypondSha256"],
        "maestroMetadataPath": str(args.maestro_metadata.resolve()),
        "maestroMetadataSha256": args.maestro_metadata_sha256,
        "maestroArchivePath": str(args.maestro_archive.resolve()),
        "maestroArchiveSha256": args.maestro_archive_sha256,
        "recordIndex": args.maestro_record_index,
        "maestroId": args.maestro_id,
        "midiSha256": args.maestro_sha256,
        "controlGate": "3/3",
        "protocolGate": "12/12",
        "unittestGate": f"{regression['passed']}/{regression['total']}; skipped=0",
    }
    write_json(args.output, result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def verify_contract(contract: dict[str, Any]) -> None:
    if contract.get("state") not in {"fixed", "technical_failure"}:
        raise ValueError(f"final contract cannot run from state {contract.get('state')!r}")
    attempts = int(contract.get("attempts", 0))
    maximum = 2 if contract.get("state") == "technical_failure" else 1
    if attempts >= maximum:
        raise ValueError("final contract has no remaining attempt")
    paths = [Path(value) for value in contract["implementationPaths"]]
    checks = {
        "implementation": aggregate_sha256(paths) == contract["implementationSha256"],
        "configuration": aggregate_sha256(
            [ROOT / "protocol" / "v1" / "config.json", ROOT / "protocol" / "v1" / "cases.json"]
        )
        == contract["configurationSha256"],
        "lilypond": sha256_path(paths[-1]) == contract["lilypondSha256"],
        "metadata": sha256_path(Path(contract["maestroMetadataPath"]))
        == contract["maestroMetadataSha256"],
        "archive": sha256_path(Path(contract["maestroArchivePath"]))
        == contract["maestroArchiveSha256"],
    }
    failed = [key for key, value in checks.items() if not value]
    if failed:
        raise ValueError(f"final contract integrity mismatch: {failed}")


def run_final(args: argparse.Namespace) -> int:
    contract = read_json(args.final_contract)
    verify_contract(contract)
    contract["attempts"] = int(contract.get("attempts", 0)) + 1
    contract["state"] = "running"
    contract["attemptStartedAt"] = now()
    write_json(args.final_contract, contract)
    final_dir = args.artifacts / "final"
    final_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any]
    try:
        metadata = read_json(Path(contract["maestroMetadataPath"]))
        record = maestro_record(metadata, int(contract["recordIndex"]))
        canonical_path = canonical_midi_path(record)
        if stable_id(canonical_path) != contract["maestroId"]:
            raise ValueError("fixed MAESTRO id changed")
        member_name = (PurePosixPath("maestro-v3.0.0") / canonical_path).as_posix()
        with zipfile.ZipFile(contract["maestroArchivePath"]) as archive:
            midi_bytes = archive.read(member_name)
        actual_midi_sha = sha256_bytes(midi_bytes)
        if actual_midi_sha != contract["midiSha256"]:
            contract["state"] = "integrity_failure"
            contract["attemptFinishedAt"] = now()
            write_json(args.final_contract, contract)
            result = {
                "schemaVersion": "1.0",
                "generatedAt": now(),
                "passed": False,
                "integrityFailure": True,
                "expectedMidiSha256": contract["midiSha256"],
                "actualMidiSha256": actual_midi_sha,
                "retryAllowed": False,
            }
            write_json(args.artifacts / "final.json", result)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 1
        midi_path = final_dir / "holdout.mid"
        midi_path.write_bytes(midi_bytes)
        result = run_new_case(midi_path, final_dir, args.lilypond)
        result.update(
            {
                "schemaVersion": "1.0",
                "generatedAt": now(),
                "maestroId": contract["maestroId"],
                "attempt": contract["attempts"],
                "retryAllowed": False,
                "integrityFailure": False,
            }
        )
        write_json(args.artifacts / "final.json", result)
        contract["state"] = "completed"
        contract["attemptFinishedAt"] = now()
        contract["resultSha256"] = sha256_path(args.artifacts / "final.json")
        write_json(args.final_contract, contract)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result["passed"] else 1
    except (OSError, zipfile.BadZipFile) as exc:
        contract["state"] = "technical_failure"
        contract["attemptFinishedAt"] = now()
        contract["technicalFailure"] = f"{type(exc).__name__}: {exc}"
        write_json(args.final_contract, contract)
        result = {
            "schemaVersion": "1.0",
            "generatedAt": now(),
            "passed": False,
            "technicalFailure": contract["technicalFailure"],
            "retryAllowed": contract["attempts"] < 2,
        }
        write_json(args.artifacts / "final.json", result)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 2


FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "0": ("01110", "10011", "10101", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "/": ("00001", "00010", "00100", "01000", "10000", "00000", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    " ": ("00000",) * 7,
}


def png_chart(path: Path, title: str, labels: list[str], series: list[tuple[str, tuple[int, int, int], list[float | None]]]) -> None:
    width, height = 720, 440
    pixels = [bytearray([255, 255, 255] * width) for _ in range(height)]

    def pixel(x: int, y: int, color: tuple[int, int, int]) -> None:
        if 0 <= x < width and 0 <= y < height:
            row = pixels[y]
            row[3 * x : 3 * x + 3] = bytes(color)

    def line(x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int]) -> None:
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for step in range(steps + 1):
            pixel(x0 + (x1 - x0) * step // steps, y0 + (y1 - y0) * step // steps, color)

    def text(x: int, y: int, value: str, color: tuple[int, int, int] = (20, 20, 20), scale: int = 2) -> None:
        cursor = x
        for character in value.upper():
            glyph = FONT.get(character, FONT[" "])
            for row_index, row in enumerate(glyph):
                for column_index, enabled in enumerate(row):
                    if enabled == "1":
                        for dx in range(scale):
                            for dy in range(scale):
                                pixel(cursor + column_index * scale + dx, y + row_index * scale + dy, color)
            cursor += 6 * scale

    left, right, top, bottom = 80, 680, 70, 350
    line(left, top, left, bottom, (30, 30, 30))
    line(left, bottom, right, bottom, (30, 30, 30))
    for fraction in range(5):
        y = bottom - (bottom - top) * fraction // 4
        line(left, y, right, y, (220, 220, 220))
        text(32, y - 7, f"{fraction / 4:.2f}", scale=1)
    text(80, 24, title, scale=2)
    group_width = (right - left) // max(1, len(labels))
    bar_width = max(8, group_width // (len(series) + 2))
    for index, label in enumerate(labels):
        center = left + group_width * index + group_width // 2
        text(center - 16, bottom + 18, label, scale=1)
        for series_index, (_, color, values) in enumerate(series):
            value = values[index]
            if value is None:
                text(center - 12, bottom - 20 - 12 * series_index, "NA", color, scale=1)
                continue
            x0 = center - len(series) * bar_width // 2 + series_index * bar_width
            y0 = bottom - int((bottom - top) * max(0.0, min(1.0, value)))
            for x in range(x0, x0 + bar_width - 2):
                for y in range(y0, bottom):
                    pixel(x, y, color)
    legend_x = 420
    for index, (name, color, _) in enumerate(series):
        for x in range(legend_x, legend_x + 16):
            for y in range(24 + index * 18, 34 + index * 18):
                pixel(x, y, color)
        text(legend_x + 24, 24 + index * 18, name, color, scale=1)
    raw = b"".join(b"\x00" + bytes(row) for row in pixels)
    def chunk(kind: bytes, content: bytes) -> bytes:
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content) & 0xFFFFFFFF)
    payload = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def plot_results(args: argparse.Namespace) -> int:
    baseline = read_json(args.baseline)
    summary = read_json(args.summary)
    final = read_json(args.final) if args.final.exists() else None
    labels = ["POLY", "METER", "AMBIG"]
    baseline_values = [float(item["pdfSuccess"]) for item in baseline["cases"]]
    new_values = [float(item["passed"]) for item in summary["cases"]]
    png_chart(
        args.output_dir / "complex_export_coverage.png",
        "COMPLEX EXPORT COVERAGE",
        labels,
        [
            ("BASELINE", (135, 135, 135), baseline_values),
            ("NEW", (38, 126, 210), new_values),
        ],
    )
    note_labels = labels + ["FINAL"]
    note_values: list[float | None] = [
        float(item["sourceNotes"]["coverage"]) for item in summary["cases"]
    ]
    note_values.append(float(final["sourceNotes"]["coverage"]) if final and "sourceNotes" in final else None)
    png_chart(
        args.output_dir / "source_note_coverage.png",
        "SOURCE NOTE COVERAGE",
        note_labels,
        [("COVERAGE", (36, 155, 96), note_values)],
    )
    output = {
        "coveragePlot": str((args.output_dir / "complex_export_coverage.png").resolve()),
        "sourceNotePlot": str((args.output_dir / "source_note_coverage.png").resolve()),
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


def record_completion(args: argparse.Namespace) -> int:
    baseline = read_json(args.artifacts / "baseline.json")
    summary = read_json(args.artifacts / "summary.json")
    regression = read_json(args.artifacts / "regression.json")
    final_path = args.artifacts / "final.json"
    final = read_json(final_path) if final_path.exists() else None
    reasons = []
    if not regression.get("gateToFinal"):
        outcome = "refuted"
        reasons.append("regression gate failed")
    elif summary.get("passed") <= 1:
        outcome = "refuted"
        reasons.append(f"control set passed {summary.get('passed')}/3")
    elif summary.get("passed") == 2:
        outcome = "open"
        reasons.append("control set passed 2/3")
    elif final is None or final.get("technicalFailure"):
        outcome = "open"
        reasons.append("final check unavailable after permitted attempts")
    elif final.get("integrityFailure"):
        outcome = "open"
        reasons.append("final MIDI integrity mismatch")
    elif final.get("passed"):
        outcome = "confirmed"
        reasons.append("control set 3/3, protocol 12/12, final check 1/1")
    else:
        outcome = "refuted"
        reasons.append("final check returned 0/1")
    result = {
        "schemaVersion": "1.0",
        "generatedAt": now(),
        "outcome": outcome,
        "reasons": reasons,
        "baselinePdf": sum(item["pdfSuccess"] for item in baseline["cases"]),
        "newPdf": summary["passed"],
        "sourceNoteCoverage": summary["sourceNoteCoverage"],
        "documentUnchanged": all(item["documentUnchanged"] for item in summary["cases"]),
        "unittest": f"{regression['passed']}/{regression['total']}",
        "protocol": f"{regression['protocolPassed']}/{regression['protocolTotal']}",
        "final": "1/1" if final and final.get("passed") else "0/1" if final else "not run",
    }
    write_json(args.output, result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser(description=__doc__)
    mode = value.add_mutually_exclusive_group()
    mode.add_argument("--preflight-final-holdout", action="store_true")
    mode.add_argument("--record-baseline-snapshot", action="store_true")
    mode.add_argument("--baseline-only", action="store_true")
    mode.add_argument("--run-control", action="store_true")
    mode.add_argument("--record-regression", action="store_true")
    mode.add_argument("--create-final-contract", action="store_true")
    mode.add_argument("--final-contract", type=Path)
    mode.add_argument("--plot-results", action="store_true")
    mode.add_argument("--record-completion", action="store_true")
    value.add_argument("--cases", type=Path)
    value.add_argument("--artifacts", type=Path)
    value.add_argument("--lilypond", type=Path, default=Path("lilypond"))
    value.add_argument("--output", type=Path)
    value.add_argument("--maestro-metadata", type=Path)
    value.add_argument("--maestro-metadata-sha256")
    value.add_argument("--maestro-archive", type=Path)
    value.add_argument("--maestro-archive-sha256")
    value.add_argument("--maestro-record-index", type=int)
    value.add_argument("--maestro-id")
    value.add_argument("--maestro-sha256")
    value.add_argument("--prior-manifest", type=Path)
    value.add_argument("--prior-artifacts", type=Path)
    value.add_argument("--published-source-tree-sha256")
    value.add_argument("--requirements", type=Path)
    value.add_argument("--requirements-sha256")
    value.add_argument("--implementation-paths", type=Path, nargs="+")
    value.add_argument("--audit-paths", type=Path, nargs="+")
    value.add_argument("--baseline-snapshot", type=Path)
    value.add_argument("--summary", type=Path)
    value.add_argument("--regression", type=Path)
    value.add_argument("--unittest-log", type=Path)
    value.add_argument("--require-no-skips", action="store_true")
    value.add_argument("--protocol-summary", type=Path)
    value.add_argument("--baseline", type=Path)
    value.add_argument("--final", type=Path)
    value.add_argument("--output-dir", type=Path)
    return value


def main() -> int:
    args = parser().parse_args()
    if args.preflight_final_holdout:
        return preflight(args)
    if args.record_baseline_snapshot:
        return baseline_snapshot(args)
    if args.baseline_only:
        return run_baseline(args)
    if args.run_control:
        return run_control(args)
    if args.record_regression:
        return record_regression(args)
    if args.create_final_contract:
        return create_contract(args)
    if args.final_contract:
        return run_final(args)
    if args.plot_results:
        return plot_results(args)
    if args.record_completion:
        return record_completion(args)
    if args.cases is not None and args.artifacts is not None:
        return run_control(args)
    raise ValueError("one experiment mode is required")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"complex PDF runner error: {exc}", file=sys.stderr)
        raise SystemExit(2)
