#!/usr/bin/env python3
"""Download, verify, and prepare the external protocol-v1 datasets."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[1]
CACHE_ROOT = ROOT / ".cache" / "data" / "v1"
DOWNLOAD_ROOT = CACHE_ROOT / "downloads"
PREPARED_ROOT = CACHE_ROOT / "prepared"
MANIFEST_PATH = ROOT / "data" / "manifest.json"
LICENSE = "CC BY-NC-SA 4.0"

ASAP_URL = "https://github.com/fosfrancesco/asap-dataset/archive/refs/tags/v1.2.tar.gz"
ASAP_SHA256 = "9cf1cc3e30c7b0025343e4b679820bf9b392319eeeba67077493bb9c27453ed9"
MAESTRO_MIDI_URL = "https://storage.googleapis.com/magentadata/datasets/maestro/v3.0.0/maestro-v3.0.0-midi.zip"
MAESTRO_MIDI_SHA256 = "70470ee253295c8d2c71e6d9d4a815189e35c89624b76d22fce5a019d5dde12c"
MAESTRO_METADATA_URL = "https://storage.googleapis.com/magentadata/datasets/maestro/v3.0.0/maestro-v3.0.0.json"
MAESTRO_METADATA_SHA256 = "f587488423d7c0abd0858ac6f1a2a0ea0482e85519eee774a90eb3feb6bd1e04"

ASAP_COUNT = 1067
MAESTRO_TEST_COUNT = 177
ASAP_ARCHIVE_PREFIX = "asap-dataset-1.2/"
ASAP_OUTPUT_PREFIX = PurePosixPath("asap-v1.2")
MAESTRO_OUTPUT_PREFIX = PurePosixPath("maestro-v3.0.0")
ASAP_ANNOTATION_FIELDS = (
    "performance_beats",
    "performance_downbeats",
    "performance_beats_type",
    "perf_time_signatures",
)


class PreparationError(RuntimeError):
    """An input violates a protocol-v1 data invariant."""


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def checked_relative(path: str, label: str) -> PurePosixPath:
    relative = PurePosixPath(path)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise PreparationError(f"unsafe {label} path in official metadata: {path!r}")
    return relative


def download_and_verify(url: str, destination: Path, expected_sha256: str) -> dict[str, object]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        partial = destination.with_name(destination.name + ".part")
        if partial.exists():
            partial.unlink()
        request = urllib.request.Request(url, headers={"User-Agent": "protocol-v1-data-preparer/1"})
        try:
            with urllib.request.urlopen(request) as response, partial.open("wb") as output:
                shutil.copyfileobj(response, output, length=1024 * 1024)
        except Exception:
            if partial.exists():
                partial.unlink()
            raise
        actual = sha256_path(partial)
        if actual != expected_sha256:
            size = partial.stat().st_size
            raise PreparationError(
                f"checksum mismatch for {url}: expected sha256 {expected_sha256}, "
                f"got {actual} ({size} bytes); refusing to unpack or substitute the URL"
            )
        os.replace(partial, destination)

    actual = sha256_path(destination)
    size = destination.stat().st_size
    if actual != expected_sha256:
        raise PreparationError(
            f"checksum mismatch for cached {destination}: expected sha256 {expected_sha256}, "
            f"got {actual} ({size} bytes); refusing to unpack or substitute the URL"
        )
    print(f"verified {destination.name}: {size} bytes sha256={actual}")
    return {
        "url": url,
        "cachePath": destination.relative_to(ROOT).as_posix(),
        "bytes": size,
        "sha256": actual,
    }


def stable_id(prefix: str, canonical_path: str) -> str:
    suffix = hashlib.sha256(canonical_path.encode("utf-8")).hexdigest()[:24]
    return f"{prefix}{suffix}"


def write_bytes(destination: Path, content: bytes) -> str:
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def copy_stream(destination: Path, source) -> str:
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with destination.open("wb") as output:
        while block := source.read(1024 * 1024):
            output.write(block)
            digest.update(block)
    return digest.hexdigest()


def file_reference(path: PurePosixPath, sha256: str) -> dict[str, str]:
    return {"path": path.as_posix(), "sha256": sha256}


def prepare_asap(archive_path: Path, output_root: Path) -> tuple[list[dict[str, object]], dict[str, object]]:
    with tarfile.open(archive_path, "r:gz") as archive:
        members = {member.name: member for member in archive.getmembers() if member.isfile()}

        def official_bytes(relative: str) -> bytes:
            name = ASAP_ARCHIVE_PREFIX + relative
            member = members.get(name)
            if member is None:
                raise PreparationError(f"ASAP v1.2 is missing required file {name}")
            stream = archive.extractfile(member)
            if stream is None:
                raise PreparationError(f"ASAP v1.2 file cannot be read: {name}")
            return stream.read()

        metadata_bytes = official_bytes("metadata.csv")
        annotation_bytes = official_bytes("asap_annotations.json")
        rows = list(csv.DictReader(io.StringIO(metadata_bytes.decode("utf-8-sig"))))
        annotations = json.loads(annotation_bytes)

        if len(rows) != ASAP_COUNT:
            raise PreparationError(
                f"ASAP v1.2 metadata has {len(rows)} performance rows, expected exactly {ASAP_COUNT}"
            )
        if len(annotations) != ASAP_COUNT:
            raise PreparationError(
                f"ASAP v1.2 annotations JSON has {len(annotations)} records, expected exactly {ASAP_COUNT}"
            )

        metadata_paths = {row["midi_performance"] for row in rows}
        archive_performance_paths = {
            name.removeprefix(ASAP_ARCHIVE_PREFIX)
            for name in members
            if name.startswith(ASAP_ARCHIVE_PREFIX)
            and name.lower().endswith((".mid", ".midi"))
            and PurePosixPath(name).name.lower() != "midi_score.mid"
        }
        if len(metadata_paths) != ASAP_COUNT or metadata_paths != archive_performance_paths:
            missing = sorted(metadata_paths - archive_performance_paths)[:3]
            extra = sorted(archive_performance_paths - metadata_paths)[:3]
            raise PreparationError(
                "ASAP v1.2 performance MIDI set does not match metadata exactly: "
                f"metadata={len(metadata_paths)}, archive={len(archive_performance_paths)}, "
                f"missing={missing}, extra={extra}"
            )

        metadata_output_path = ASAP_OUTPUT_PREFIX / "metadata.csv"
        annotation_output_path = ASAP_OUTPUT_PREFIX / "asap_annotations.json"
        metadata_sha = write_bytes(output_root / metadata_output_path, metadata_bytes)
        annotation_sha = write_bytes(output_root / annotation_output_path, annotation_bytes)

        entries: list[dict[str, object]] = []
        for row in sorted(rows, key=lambda item: item["midi_performance"]):
            midi_source = checked_relative(row["midi_performance"], "ASAP MIDI")
            tsv_source = checked_relative(row["performance_annotations"], "ASAP annotation TSV")
            record = annotations.get(midi_source.as_posix())
            if not isinstance(record, dict):
                raise PreparationError(
                    f"ASAP v1.2 annotations JSON has no record for {midi_source.as_posix()}"
                )
            missing_fields = [field for field in ASAP_ANNOTATION_FIELDS if field not in record]
            if missing_fields:
                raise PreparationError(
                    f"ASAP v1.2 record {midi_source.as_posix()} lacks annotation fields {missing_fields}"
                )

            midi_member_name = ASAP_ARCHIVE_PREFIX + midi_source.as_posix()
            tsv_member_name = ASAP_ARCHIVE_PREFIX + tsv_source.as_posix()
            try:
                midi_member = members[midi_member_name]
                tsv_member = members[tsv_member_name]
            except KeyError as error:
                raise PreparationError(f"ASAP v1.2 is missing referenced file {error.args[0]}") from error

            midi_stream = archive.extractfile(midi_member)
            tsv_stream = archive.extractfile(tsv_member)
            if midi_stream is None or tsv_stream is None:
                raise PreparationError(f"ASAP v1.2 referenced file cannot be read: {midi_source}")
            midi_output_path = ASAP_OUTPUT_PREFIX / midi_source
            tsv_output_path = ASAP_OUTPUT_PREFIX / tsv_source
            midi_sha = copy_stream(output_root / midi_output_path, midi_stream)
            tsv_sha = copy_stream(output_root / tsv_output_path, tsv_stream)

            annotation_references = {
                field: {
                    "path": annotation_output_path.as_posix(),
                    "sha256": annotation_sha,
                    "record": midi_source.as_posix(),
                    "field": field,
                }
                for field in ASAP_ANNOTATION_FIELDS
            }
            entries.append(
                {
                    "id": stable_id("asap-", midi_source.as_posix()),
                    "source": "ASAP",
                    "version": "1.2",
                    "author": row["composer"],
                    "composer": row["composer"],
                    "work": row["title"],
                    "license": LICENSE,
                    "purpose": "protocol_v1_beat_meter_and_timing_evaluation",
                    "midi": file_reference(midi_output_path, midi_sha),
                    "annotationTsv": file_reference(tsv_output_path, tsv_sha),
                    "annotations": annotation_references,
                }
            )

    return entries, {
        "version": "1.2",
        "license": LICENSE,
        "metadata": file_reference(metadata_output_path, metadata_sha),
        "annotationIndex": file_reference(annotation_output_path, annotation_sha),
        "annotationStructure": {
            "format": "one shared JSON index plus one combined TSV per performance",
            "fields": list(ASAP_ANNOTATION_FIELDS),
        },
    }


def prepare_maestro(
    midi_archive_path: Path, metadata_path: Path, output_root: Path
) -> tuple[list[dict[str, object]], dict[str, object]]:
    metadata_bytes = metadata_path.read_bytes()
    metadata = json.loads(metadata_bytes)
    required_columns = {
        "canonical_composer",
        "canonical_title",
        "split",
        "year",
        "midi_filename",
    }
    if not isinstance(metadata, dict) or not required_columns.issubset(metadata):
        raise PreparationError("MAESTRO v3.0.0 metadata JSON does not have the expected column mapping")

    indices = sorted(metadata["split"], key=int)
    test_indices = [index for index in indices if metadata["split"][index] == "test"]
    if len(test_indices) != MAESTRO_TEST_COUNT:
        raise PreparationError(
            f"MAESTRO v3.0.0 metadata has {len(test_indices)} split=test rows, "
            f"expected exactly {MAESTRO_TEST_COUNT}"
        )

    metadata_output_path = MAESTRO_OUTPUT_PREFIX / "maestro-v3.0.0.json"
    metadata_sha = write_bytes(output_root / metadata_output_path, metadata_bytes)
    entries: list[dict[str, object]] = []
    canonical_paths: set[str] = set()
    with zipfile.ZipFile(midi_archive_path) as archive:
        archive_names = set(archive.namelist())
        for index in test_indices:
            canonical_path = checked_relative(metadata["midi_filename"][index], "MAESTRO MIDI")
            if canonical_path.as_posix() in canonical_paths:
                raise PreparationError(f"duplicate MAESTRO test MIDI path: {canonical_path}")
            canonical_paths.add(canonical_path.as_posix())
            archive_name = (MAESTRO_OUTPUT_PREFIX / canonical_path).as_posix()
            if archive_name not in archive_names:
                raise PreparationError(
                    f"MAESTRO v3.0.0 MIDI archive is missing metadata path {archive_name}"
                )
            output_path = MAESTRO_OUTPUT_PREFIX / canonical_path
            with archive.open(archive_name) as source:
                midi_sha = copy_stream(output_root / output_path, source)

            entry: dict[str, object] = {
                "id": stable_id("maestro-", canonical_path.as_posix()),
                "source": "MAESTRO",
                "version": "3.0.0",
                "split": "test",
                "canonicalMidiPath": canonical_path.as_posix(),
                "composer": metadata["canonical_composer"][index],
                "title": metadata["canonical_title"][index],
                "license": LICENSE,
                "purpose": "protocol_v1_held_out_midi_evaluation",
                "midi": file_reference(output_path, midi_sha),
            }
            year = metadata["year"].get(index)
            if year not in (None, ""):
                entry["year"] = year
            entries.append(entry)

    entries.sort(key=lambda item: item["canonicalMidiPath"])
    return entries, {
        "version": "3.0.0",
        "license": LICENSE,
        "metadata": file_reference(metadata_output_path, metadata_sha),
    }


def install_prepared_root(temporary_root: Path) -> None:
    if PREPARED_ROOT.exists():
        shutil.rmtree(PREPARED_ROOT)
    os.replace(temporary_root, PREPARED_ROOT)


def write_manifest(manifest: dict[str, object]) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = MANIFEST_PATH.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, MANIFEST_PATH)


def main() -> int:
    DOWNLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    asap_archive = DOWNLOAD_ROOT / "asap-v1.2.tar.gz"
    maestro_midi_archive = DOWNLOAD_ROOT / "maestro-v3.0.0-midi.zip"
    maestro_metadata = DOWNLOAD_ROOT / "maestro-v3.0.0.json"

    # Every official input is verified before either archive is opened for extraction.
    asap_download = download_and_verify(ASAP_URL, asap_archive, ASAP_SHA256)
    maestro_midi_download = download_and_verify(
        MAESTRO_MIDI_URL, maestro_midi_archive, MAESTRO_MIDI_SHA256
    )
    maestro_metadata_download = download_and_verify(
        MAESTRO_METADATA_URL, maestro_metadata, MAESTRO_METADATA_SHA256
    )

    temporary_root = Path(tempfile.mkdtemp(prefix="prepared-", dir=CACHE_ROOT))
    try:
        asap_entries, asap_source = prepare_asap(asap_archive, temporary_root)
        maestro_entries, maestro_source = prepare_maestro(
            maestro_midi_archive, maestro_metadata, temporary_root
        )
        entries = asap_entries + maestro_entries
        ids = [entry["id"] for entry in entries]
        if len(ids) != len(set(ids)):
            raise PreparationError("generated dataset identifiers are not unique")
        install_prepared_root(temporary_root)
    except Exception:
        if temporary_root.exists():
            shutil.rmtree(temporary_root)
        raise

    asap_source["downloads"] = [asap_download]
    maestro_source["downloads"] = [maestro_midi_download, maestro_metadata_download]
    manifest: dict[str, object] = {
        "schemaVersion": 1,
        "preparedDataRoot": PREPARED_ROOT.relative_to(ROOT).as_posix(),
        "sources": {"ASAP": asap_source, "MAESTRO": maestro_source},
        "counts": {"ASAP": len(asap_entries), "MAESTRO": len(maestro_entries), "total": len(entries)},
        "entries": entries,
        "excludedSources": [
            {
                "id": "2bu8fcFHn24",
                "excluded": True,
                "reason": "unverified_provenance_and_rights",
            }
        ],
    }
    write_manifest(manifest)
    print(f"prepared ASAP entries: {len(asap_entries)}")
    print(f"prepared MAESTRO split=test entries: {len(maestro_entries)}")
    print(f"wrote {MANIFEST_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except PreparationError as error:
        print(f"data preparation failed: {error}", file=sys.stderr)
        raise SystemExit(1)
