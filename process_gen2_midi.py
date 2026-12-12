"""
midi2dict.py
------------
Convert a MIDI file into the JSON-like dict used in the JS version.

Dependencies:
    pip install pretty_midi mido

Your own module `tonality.py` (already in the project) must be importable.
"""

from __future__ import annotations
import os
import shlex
import mido
import asyncio
from pathlib import Path
from typing import List, Dict, Any, Optional

import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

from tonality import KEYS, loss   # ← uses your existing helpers
from process_gen2 import process


class ScoreCompileError(ValueError):
    """Deterministic invalid notation, not a transient inference failure."""


async def run_subprocess(command: str, cwd: str | None = None):
    """Run a subprocess asynchronously and log its output."""
    process = await asyncio.create_subprocess_exec(
        *shlex.split(command),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=120)
    except (TimeoutError, asyncio.CancelledError):
        if process.returncode is None:
            process.kill()
        await process.communicate()
        raise
    if process.returncode != 0:
        logger.warning('LilyPond compile rejected: exit=%s diagnostic_bytes=%s',process.returncode,len(stderr))
        invalid_notation = any(marker in stderr.lower() for marker in (
            b'not a duration',b'syntax error',b'unknown escaped string',b'not a note name'))
        if process.returncode == 1 and invalid_notation:
            raise ScoreCompileError('score notation did not compile')
        raise RuntimeError('score renderer process failed')

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _best_key(pitches: List[int]) -> Dict[str, str]:
    """Return the key‐dict from KEYS with minimal loss for the pitch set."""
    best = min(KEYS, key=lambda k: loss(pitches, k))
    return best


def _collect_notes(track: mido.MidiTrack) -> List[Dict[str, Any]]:
    """
    Parse note-on / note-off pairs from a single track (delta-ticks preserved).
    Return list of dicts like the JS version.
    """
    notes: List[Dict[str, Any]] = []
    stack: Dict[str, Dict[str, int]] = {}     # channel_pitch → {t,vel,p}
    t = 0                                     # absolute tick

    for msg in track:
        t += msg.time                         # mido keeps .time in ticks
        if msg.type == "note_on" and msg.velocity > 0:
            stack[f"{msg.channel}_{msg.note}"] = {
                "t": t, "vel": msg.velocity, "p": msg.note
            }
        elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            k = f"{msg.channel}_{msg.note}"
            start = stack.pop(k, None)
            if start:
                notes.append({
                    "p"      : start["p"],
                    "start"  : start["t"],
                    "dur"    : t - start["t"],
                    "vel"    : start["vel"],
                    "enabled": True,
                    "hand"   : None
                })
    return notes


def _initial_time_signature(midi_data: mido.MidiFile) -> Dict[str, int]:
    """Return the earliest MIDI time signature, defaulting to 4/4.

    Piano transcription MIDI normally carries a 4/4 event at tick zero.  The
    old converter ignored it and inferred a meter from performed note lengths,
    which could turn a 4/4 song into 6/4 and eventually desynchronise LilyPond
    bar lines.
    """
    signatures: List[tuple[int, int, int]] = []
    for track in midi_data.tracks:
        absolute_tick = 0
        for msg in track:
            absolute_tick += msg.time
            if msg.type == "time_signature":
                signatures.append((absolute_tick, msg.numerator, msg.denominator))
    if not signatures:
        return {"numerator": 4, "denominator": 4}
    _, numerator, denominator = min(signatures, key=lambda item: item[0])
    if numerator <= 0 or denominator not in {1, 2, 4, 8, 16, 32}:
        logger.warning(
            "Unsupported MIDI time signature %s/%s; using 4/4",
            numerator,
            denominator,
        )
        return {"numerator": 4, "denominator": 4}
    return {"numerator": int(numerator), "denominator": int(denominator)}


# ---------------------------------------------------------------------------
# main converter
# ---------------------------------------------------------------------------

def parse_midi(path: str | Path, track_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Convert `path` MIDI into the JS-style dict.

    track_id:
        None      - choose the *longest* (most events) track (≃ melody)
        "all"     - merge all midi tracks (except track 0 with tempo/meta)
        "0".."N"  - parse that numbered track

    Returns dict with keys:
        ppq, notes, barsTicks, breaks, tonic
    """
    midi_data = mido.MidiFile(path)
    ppq = midi_data.ticks_per_beat or 480

    # --- choose tracks -------------------------------------------------------
    if track_id is None:
        # pick the track with the most events (skip track 0)
        track = max(midi_data.tracks[0:], key=len, default=midi_data.tracks[0])
        tracks = [track]
    elif track_id == "all":
        tracks = midi_data.tracks[1:]        # skip meta track 0
    else:
        idx = int(track_id)
        if idx >= len(midi_data.tracks):
            raise IndexError("track_id out of range")
        tracks = [midi_data.tracks[idx]]

    # --- collect notes -------------------------------------------------------
    notes: List[Dict[str, Any]] = []
    for tr in tracks:
        notes.extend(_collect_notes(tr))

    if not notes:
        raise ValueError("No note events found in chosen track(s).")

    # --- bars list -----------------------------------------------------------
    max_tick = max(n["start"] + n["dur"] for n in notes)
    time_signature = _initial_time_signature(midi_data)
    bar_ticks = round(
        ppq
        * time_signature["numerator"]
        * 4
        / time_signature["denominator"]
    )
    bars = list(range(0, int(max_tick + bar_ticks), bar_ticks))
    breaks: List[int] = []                           # empty per requirement

    # --- tonic ---------------------------------------------------------------
    tonic = _best_key([n["p"] for n in notes])

    return {
        "ppq"       : ppq,
        "notes"     : notes,
        "barsTicks" : bars,
        "breaks"    : breaks,
        "tonic"     : tonic,
        "timeSignature": time_signature,
    }


async def convert_midi_to_lilypond_gen2(
    midi_path: str, 
    output_pdf_path: str | None = None, 
    lyrics_lily: str | None = None,
    title: str | None = None,
    method: str | None = None,
) -> tuple[str, str]:
    """Convert MIDI using the process_gen2 pipeline and generate a PDF.
    
    Args:
        midi_path: Path to the input MIDI file
        output_pdf_path: Optional output PDF path (auto-generated if None)
        lyrics_lily: Optional LilyPond lyrics block
        title: Song title for the header (displayed at the top center)
        method: Conversion method name for the footer (e.g., "PiCoGen", "Piano Cover")
    """
    midi_dict = parse_midi(midi_path)
    lily = process(midi_dict, lyrics_lily=lyrics_lily, title=title, method=method)
    if output_pdf_path is None:
        base, _ = os.path.splitext(midi_path)
        output_pdf_path = f"{base}_new_version.pdf"

    lily_path = output_pdf_path.replace('.pdf', '.ly')
    with open(lily_path, 'w', encoding='utf-8') as f:
        f.write(lily)
    abs_path = os.path.abspath(lily_path)
    cmd = f"lilypond -o {shlex.quote(output_pdf_path.replace('.pdf', ''))} {shlex.quote(abs_path)}"
    await run_subprocess(cmd)
    return output_pdf_path, lily_path


# ---------------------------------------------------------------------------
# CLI test run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        logger.error("Usage: python midi2dict.py file.mid [track_id]")
        sys.exit(1)

    midi_dict = parse_midi(sys.argv[1], track_id=None if len(sys.argv) == 2 else sys.argv[2])
    open('file.lily', 'w').write(process(midi_dict))
    # print(json.dumps(midi_dict, indent=2))