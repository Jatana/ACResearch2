"""LilyPond score generation, structural validation, and PDF checks."""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import subprocess
from typing import Any


LILYPOND_VERSION = "2.26.0"
_PITCH_NAMES = ("c", "cis", "d", "dis", "e", "f", "fis", "g", "gis", "a", "ais", "b")
_PITCH_CLASS = {name: value for value, name in enumerate(_PITCH_NAMES)}
_DURATION_RE = re.compile(r"1\*(\d+)/(\d+)")
_NOTE_RE = re.compile(
    r"^(c|cis|d|dis|e|f|fis|g|gis|a|ais|b)([',]*)(\d+)(\.*)"
    r"(?:\*(\d+)/(\d+))?(?:\s+(~))?$"
)
_META_RE = re.compile(
    r"^% NOTE sourceNoteId=(n-[0-9]{6}) tieSegment=(single|start|middle|end) "
    r"hand=(right|left) barIndex=(\d+)$"
)


class LilyPondError(ValueError):
    """Raised when a score cannot be generated or structurally validated."""


def _duration(ticks: int, ppq: int) -> str:
    if ticks <= 0:
        raise LilyPondError("LilyPond durations must be positive")
    value = Fraction(ticks, 4 * ppq)
    return f"1*{value.numerator}/{value.denominator}"


def _duration_ticks(numerator: int, denominator: int, ppq: int) -> int:
    value = Fraction(numerator, denominator) * (4 * ppq)
    if value.denominator != 1:
        raise LilyPondError("LilyPond duration does not resolve to an integer tick")
    return value.numerator


def _note_duration(ticks: int, ppq: int) -> str:
    value = Fraction(ticks, 4 * ppq)
    for denominator in (1, 2, 4, 8, 16, 32, 64, 128, 256):
        for dots in range(4):
            dotted = Fraction((2 ** (dots + 1)) - 1, (2**dots) * denominator)
            if value == dotted:
                return f"{denominator}{'.' * dots}"
    fallback = _duration(ticks, ppq)
    return fallback


def _parsed_note_duration(base: int, dots: str, numerator: str | None, denominator: str | None, ppq: int) -> int:
    value = Fraction((2 ** (len(dots) + 1)) - 1, (2 ** len(dots)) * base)
    if numerator is not None and denominator is not None:
        value *= Fraction(int(numerator), int(denominator))
    ticks = value * (4 * ppq)
    if ticks.denominator != 1:
        raise LilyPondError("LilyPond note duration does not resolve to an integer tick")
    return ticks.numerator


def _pitch(midi: int) -> str:
    if not 0 <= midi <= 127:
        raise LilyPondError(f"MIDI pitch is out of range: {midi}")
    octave = midi // 12 - 1
    marks = "'" * max(0, octave - 3) + "," * max(0, 3 - octave)
    return f"{_PITCH_NAMES[midi % 12]}{marks}"


def _midi_pitch(name: str, marks: str) -> int:
    octave = 3 + marks.count("'") - marks.count(",")
    midi = (octave + 1) * 12 + _PITCH_CLASS[name]
    if not 0 <= midi <= 127:
        raise LilyPondError(f"parsed LilyPond pitch is out of range: {name}{marks}")
    return midi


def _recognized_document(document: dict[str, Any]) -> None:
    if document.get("status") != "recognized":
        raise LilyPondError("PDF generation requires a recognized document")
    bars = document.get("barsTicks")
    if not bars or bars[0] != 0:
        raise LilyPondError("recognized document must start barsTicks at 0")
    if document.get("endTick", 0) <= 0:
        raise LilyPondError("recognized document must have a positive endTick")
    if any(segment.get("status") != "recognized" for segment in document.get("meterSegments", [])):
        raise LilyPondError("every meter segment must be recognized")


def _meter_at(document: dict[str, Any], tick: int) -> tuple[int, int]:
    segments = document["meterSegments"]
    index = bisect_right([segment["startTick"] for segment in segments], tick) - 1
    segment = segments[index]
    return segment["numerator"], segment["denominator"]


def _global_music(document: dict[str, Any]) -> list[str]:
    ppq = document["ppq"]
    end_tick = document["endTick"]
    bars = document["barsTicks"]
    lines = ["global = {", "  \\cadenzaOn"]
    previous_meter: tuple[int, int] | None = None
    for index, start in enumerate(bars):
        meter = _meter_at(document, start)
        if meter != previous_meter:
            lines.append(f"  \\time {meter[0]}/{meter[1]}")
            previous_meter = meter
        stop = bars[index + 1] if index + 1 < len(bars) else end_tick
        if stop <= start:
            raise LilyPondError("bar intervals must have positive duration")
        lines.append(f"  s{_duration(stop - start, ppq)}")
        lines.append('  \\bar "|"' if index + 1 < len(bars) else '  \\bar "|."')
    lines.extend(["  \\cadenzaOff", "}"])
    return lines


def _voice_lines(
    hand: str, voice_index: int, voice_count: int, notes: list[dict[str, Any]], document: dict[str, Any]
) -> list[str]:
    ppq = document["ppq"]
    end_tick = document["endTick"]
    voice_commands = ("\\voiceOne", "\\voiceTwo", "\\voiceThree", "\\voiceFour")
    command = "\\oneVoice" if voice_count == 1 else voice_commands[min(voice_index, len(voice_commands) - 1)]
    lines = [f'  \\new Voice = "{hand}_voice_{voice_index + 1}" \\absolute {{', f"    {command}"]
    cursor = 0
    for note in sorted(notes, key=lambda item: (item["start"], item["p"])):
        if note["hand"] != hand:
            raise LilyPondError(f"voice changes hand: {hand}")
        if note["start"] < cursor:
            raise LilyPondError(f"allocated voice contains overlapping notes: {hand} voice {voice_index + 1}")
        if note["start"] > cursor:
            lines.append(f"    s{_duration(note['start'] - cursor, ppq)}")
        lines.append(
            "    % NOTE "
            f"sourceNoteId={note['sourceNoteId']} tieSegment={note['tieSegment']} "
            f"hand={note['hand']} barIndex={note['barIndex']}"
        )
        tied = " ~" if note["tieSegment"] in {"start", "middle"} else ""
        lines.append(f"    {_pitch(note['p'])}{_note_duration(note['dur'], ppq)}{tied}")
        cursor = note["start"] + note["dur"]
    if cursor < end_tick:
        lines.append(f"    s{_duration(end_tick - cursor, ppq)}")
    if cursor > end_tick:
        raise LilyPondError(f"source note exceeds endTick: {source_id}")
    lines.append("  }")
    return lines


def _allocate_voices(source_groups: list[list[dict[str, Any]]]) -> list[list[dict[str, Any]]]:
    voices: list[list[dict[str, Any]]] = []
    voice_ends: list[int] = []
    ordered = sorted(source_groups, key=lambda notes: (notes[0]["start"], notes[0]["sourceNoteId"]))
    for notes in ordered:
        start = min(note["start"] for note in notes)
        stop = max(note["start"] + note["dur"] for note in notes)
        for index, voice_end in enumerate(voice_ends):
            if voice_end <= start:
                voices[index].extend(notes)
                voice_ends[index] = stop
                break
        else:
            voices.append(list(notes))
            voice_ends.append(stop)
    return voices


def render_score(document: dict[str, Any], title: str = "MIDI notation") -> str:
    """Render a recognized canonical document as deterministic LilyPond source."""
    _recognized_document(document)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    order: list[str] = []
    for note in document["notes"]:
        source_id = note["sourceNoteId"]
        if source_id not in grouped:
            order.append(source_id)
        grouped[source_id].append(note)

    lines = [
        f'\\version "{LILYPOND_VERSION}"',
        "",
        "\\header {",
        f'  title = "{title.replace(chr(34), chr(39))}"',
        "  tagline = ##f",
        "}",
        "",
        *_global_music(document),
        "",
    ]
    for hand in ("right", "left"):
        variable = "rightHand" if hand == "right" else "leftHand"
        lines.extend([f"{variable} = <<", "  \\new NullVoice { \\global }"])
        source_groups = [grouped[source_id] for source_id in order if grouped[source_id][0]["hand"] == hand]
        voices = _allocate_voices(source_groups)
        for voice_index, notes in enumerate(voices):
            lines.extend(_voice_lines(hand, voice_index, len(voices), notes, document))
        lines.extend([">>", ""])
    lines.extend(
        [
            "\\score {",
            "  \\new PianoStaff <<",
            '    \\new Staff = "right" \\with { midiInstrument = "acoustic grand" } { \\rightHand }',
            '    \\new Staff = "left" \\with { midiInstrument = "acoustic grand" } { \\clef bass \\leftHand }',
            "  >>",
            "  \\layout { }",
            "}",
            "",
        ]
    )
    return "\n".join(lines)


def expected_inventory(document: dict[str, Any]) -> list[dict[str, Any]]:
    inventory = [
        {
            "sourceNoteId": note["sourceNoteId"],
            "tieSegment": note["tieSegment"],
            "p": note["p"],
            "startTick": note["start"],
            "durationTicks": note["dur"],
            "staff": note["hand"],
            "barIndex": note["barIndex"],
            "tiedToNext": note["tieSegment"] in {"start", "middle"},
        }
        for note in document["notes"]
    ]
    return sorted(inventory, key=_inventory_key)


def _inventory_key(item: dict[str, Any]) -> tuple[Any, ...]:
    return (item["startTick"], item["staff"], item["p"], item["sourceNoteId"], item["tieSegment"])


def _extract_global_bars(source: str, ppq: int) -> list[int]:
    match = re.search(r"(?ms)^global = \{\n(.*?)^\}$", source)
    if not match:
        raise LilyPondError("global music block is missing")
    cursor = 0
    bars = [0]
    for raw_line in match.group(1).splitlines():
        line = raw_line.strip()
        if line.startswith("s1*"):
            duration = _DURATION_RE.search(line)
            if not duration:
                raise LilyPondError(f"invalid global skip: {line}")
            cursor += _duration_ticks(int(duration.group(1)), int(duration.group(2)), ppq)
        elif line == '\\bar "|"':
            bars.append(cursor)
    if any(left >= right for left, right in zip(bars, bars[1:])):
        raise LilyPondError("parsed bar starts are not strictly increasing")
    return bars


def _staff_block(source: str, variable: str) -> str:
    start = source.find(f"{variable} = <<")
    if start < 0:
        raise LilyPondError(f"staff music block is missing: {variable}")
    end = source.find("\n>>", start)
    if end < 0:
        raise LilyPondError(f"staff music block is not closed: {variable}")
    return source[start:end]


def parse_score_inventory(source: str, ppq: int) -> list[dict[str, Any]]:
    """Parse generated note constructions instead of trusting note comments."""
    if f'\\version "{LILYPOND_VERSION}"' not in source:
        raise LilyPondError(f"score must declare LilyPond {LILYPOND_VERSION}")
    if "\\new PianoStaff" not in source:
        raise LilyPondError("score must contain PianoStaff")
    bars = _extract_global_bars(source, ppq)
    parsed: list[dict[str, Any]] = []

    for hand, variable in (("right", "rightHand"), ("left", "leftHand")):
        block = _staff_block(source, variable)
        cursor: int | None = None
        pending: re.Match[str] | None = None
        for raw_line in block.splitlines()[1:]:
            line = raw_line.strip()
            if line.startswith("\\new Voice ="):
                if cursor is not None:
                    raise LilyPondError("nested voice block")
                cursor = 0
                pending = None
                continue
            if line in {"\\oneVoice", "\\voiceOne", "\\voiceTwo", "\\voiceThree", "\\voiceFour"}:
                continue
            if cursor is None:
                continue
            if line == "}":
                if pending is not None:
                    raise LilyPondError("note metadata is not followed by a note construction")
                cursor = None
                continue
            metadata = _META_RE.match(line)
            if metadata:
                if pending is not None:
                    raise LilyPondError("two note comments precede one construction")
                pending = metadata
                continue
            if line.startswith("s1*"):
                if pending is not None:
                    raise LilyPondError("a skip separates note metadata from its construction")
                duration = _DURATION_RE.search(line)
                if not duration:
                    raise LilyPondError(f"invalid voice skip: {line}")
                cursor += _duration_ticks(int(duration.group(1)), int(duration.group(2)), ppq)
                continue
            note_match = _NOTE_RE.match(line)
            if note_match:
                if pending is None:
                    raise LilyPondError("a note construction has no machine-readable comment")
                pitch_name, marks, base, dots, numerator, denominator, tied = note_match.groups()
                duration_ticks = _parsed_note_duration(int(base), dots, numerator, denominator, ppq)
                start_tick = cursor
                bar_index = bisect_right(bars, start_tick) - 1
                if pending.group(3) != hand:
                    raise LilyPondError("note comment hand disagrees with the staff construction")
                if int(pending.group(4)) != bar_index:
                    raise LilyPondError("note comment barIndex disagrees with parsed timing")
                parsed.append(
                    {
                        "sourceNoteId": pending.group(1),
                        "declaredTieSegment": pending.group(2),
                        "p": _midi_pitch(pitch_name, marks),
                        "startTick": start_tick,
                        "durationTicks": duration_ticks,
                        "staff": hand,
                        "barIndex": bar_index,
                        "tiedToNext": tied == "~",
                    }
                )
                cursor += duration_ticks
                pending = None
                continue
            if line and not line.startswith("%"):
                raise LilyPondError(f"unsupported construction inside voice: {line}")
        if cursor is not None:
            raise LilyPondError(f"unclosed voice in {variable}")

    by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in parsed:
        by_source[item["sourceNoteId"]].append(item)
    inventory: list[dict[str, Any]] = []
    for source_id, items in by_source.items():
        items.sort(key=lambda item: item["startTick"])
        if len(items) == 1:
            roles = ["single"]
        else:
            roles = ["start", *(["middle"] * (len(items) - 2)), "end"]
            if any(left["startTick"] + left["durationTicks"] != right["startTick"] for left, right in zip(items, items[1:])):
                raise LilyPondError(f"tied segments are not contiguous: {source_id}")
        for index, (item, role) in enumerate(zip(items, roles)):
            expected_tie = index + 1 < len(items)
            if item["tiedToNext"] != expected_tie:
                raise LilyPondError(f"tie construction is invalid: {source_id}")
            if item.pop("declaredTieSegment") != role:
                raise LilyPondError(f"note comment tieSegment disagrees with parsed ties: {source_id}")
            item["tieSegment"] = role
            inventory.append(item)
    return sorted(inventory, key=_inventory_key)


def validate_score(document: dict[str, Any], source: str) -> list[dict[str, Any]]:
    actual = parse_score_inventory(source, document["ppq"])
    expected = expected_inventory(document)
    if actual != expected:
        raise LilyPondError(f"score inventory differs from canonical JSON\nexpected={expected!r}\nactual={actual!r}")
    return actual


def write_score_artifacts(document: dict[str, Any], output_dir: str | Path, title: str) -> tuple[Path, Path]:
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    source = render_score(document, title=title)
    inventory = validate_score(document, source)
    score_path = destination / "score.ly"
    inventory_path = destination / "score-inventory.json"
    score_path.write_text(source, encoding="utf-8")
    inventory_path.write_text(json.dumps(inventory, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return score_path, inventory_path


def compile_pdf(score_path: str | Path, lilypond: str | Path = "lilypond") -> dict[str, Any]:
    """Run LilyPond and return technical PDF checks with persistent logs."""
    score = Path(score_path).resolve()
    output_dir = score.parent
    if not output_dir.is_dir():
        raise LilyPondError("LilyPond output directory must already exist")
    executable = str(lilypond)
    cache_dir = output_dir / ".cache"
    cache_dir.mkdir(exist_ok=True)
    environment = os.environ.copy()
    environment["XDG_CACHE_HOME"] = str(cache_dir)
    version_process = subprocess.run(
        [executable, "--version"], text=True, capture_output=True, check=False, env=environment
    )
    version_line = version_process.stdout.splitlines()[0] if version_process.stdout else ""
    command = [executable, "--pdf", f"--output={output_dir}", str(score)]
    process = subprocess.run(command, text=True, capture_output=True, check=False, env=environment)
    stdout_path = output_dir / "stdout.log"
    stderr_path = output_dir / "stderr.log"
    stdout_path.write_text(process.stdout, encoding="utf-8")
    stderr_path.write_text(process.stderr, encoding="utf-8")
    pdf_path = output_dir / f"{score.stem}.pdf"
    signature = b""
    size_bytes = 0
    page_count = 0
    pdf_error: str | None = None
    if pdf_path.exists():
        size_bytes = pdf_path.stat().st_size
        with pdf_path.open("rb") as stream:
            signature = stream.read(5)
        try:
            from pypdf import PdfReader

            page_count = len(PdfReader(str(pdf_path)).pages)
        except Exception as exc:  # pragma: no cover - exact parser failures depend on pypdf
            pdf_error = str(exc)
    result = {
        "command": command,
        "lilypondVersion": version_line,
        "expectedLilypondVersion": LILYPOND_VERSION,
        "exitCode": process.returncode,
        "pdfPath": str(pdf_path),
        "stdoutPath": str(stdout_path),
        "stderrPath": str(stderr_path),
        "signature": signature.decode("ascii", errors="replace"),
        "sizeBytes": size_bytes,
        "pageCount": page_count,
        "pdfError": pdf_error,
    }
    result["technicalValid"] = (
        process.returncode == 0
        and LILYPOND_VERSION in version_line
        and signature == b"%PDF-"
        and size_bytes > 0
        and page_count >= 1
        and pdf_error is None
    )
    return result
