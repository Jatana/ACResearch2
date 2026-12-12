"""
circle_of_fifths.py
-------------------
Utilities for key signatures, loss–to–key scoring, and
enharmonic spelling in pure Python.

The module keeps the original data model:

    key = {
        'mode' : 'M' | 'm',   # major / minor
        'pc'   : 0‥11,        # tonic pitch-class (C = 0 … B = 11)
        'name' : 'C' | 'G' | 'Fis' …,   # printed key name
        'acc'  : 0‥11         # index in the circle (♯ or ♭ count)
    }
"""

from __future__ import annotations
from typing   import Dict, List, Tuple

import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# helpers: natural letters, orders of sharps / flats
# ---------------------------------------------------------------------------
NAT_PCS     = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
SHARP_ORDER = ['F', 'C', 'G', 'D', 'A', 'E', 'B']          # add sharps in this order
FLAT_ORDER  = ['B', 'E', 'A', 'D', 'G', 'C', 'F']          # add flats in this order


def build_circle(names, seq):
    """pc → {'name': str, 'acc': index_in_circle}"""
    return {pc: {'name': names[i], 'acc': i}              # acc = “how many sharps / flats”
            for i, pc in enumerate(seq)}


def spell_diatonic(num_acc, kind):                        # kind = 'sharp' | 'flat'
    """Return {pitch-class: note-name} for the 7 scale-tones of one key."""
    offsets = {l: 0 for l in NAT_PCS}                     # start natural
    order   = SHARP_ORDER if kind == 'sharp' else FLAT_ORDER
    step    = 1 if kind == 'sharp' else -1

    # apply the necessary accidentals (wraps automatically > 7 → double-sharps/flats)
    for i in range(num_acc):
        letter = order[i % 7]
        offsets[letter] += step

    # build pc → name map
    pc2name = {}
    for letter, off in offsets.items():
        pc   = (NAT_PCS[letter] + off) % 12
        name = letter + ('#' * off if off > 0 else 'b' * (-off))
        pc2name[pc] = name
    return pc2name


# ---------------------------------------------------------------------------
# 1.  keys around the circle of fifths
# ---------------------------------------------------------------------------
SHARP_SEQ = [0,7,2,9,4,11,6,1,8,3,10,5]
MAJ_SHARP = build_circle(
    ['C','G','D','A','E','H','Fis','Cis','Gis','Dis','Ais','Eis'], SHARP_SEQ)
MIN_SHARP = build_circle(
    ['a','e','h','fis','cis','gis','dis','ais','eis','his','fisis','cisis'], SHARP_SEQ)

FLAT_SEQ  = [0,5,10,3,8,1,6,11,4,9,2,7]
MAJ_FLAT  = build_circle(
    ['C','F','B','Es','As','Des','Ges','Ces','Fes','Bes','Eses','Ases'], FLAT_SEQ)
MIN_FLAT  = build_circle(
    ['a','d','g','c','f','b','es','as','des','ges','ces','fes'], FLAT_SEQ)

KEYS = []                                                   # ← the final list
for pc in range(12):
    # -- major / minor on the *sharp* side
    ks  = MAJ_SHARP[pc]
    KEYS.append({'mode':'M', 'pc': pc, **ks,
                 'diatonic': spell_diatonic(ks['acc'], 'sharp')})

    ks  = MIN_SHARP[pc]
    tonic = (pc + 9) % 12                                   # relative minor tonic
    KEYS.append({'mode':'m', 'pc': tonic, **ks,
                 'diatonic': spell_diatonic(ks['acc'], 'sharp')})

    # -- major / minor on the *flat* side
    kf  = MAJ_FLAT[pc]
    KEYS.append({'mode':'M', 'pc': pc, **kf,
                 'diatonic': spell_diatonic(kf['acc'], 'flat')})

    kf  = MIN_FLAT[pc]
    tonic = (pc + 9) % 12
    KEYS.append({'mode':'m', 'pc': tonic, **kf,
                 'diatonic': spell_diatonic(kf['acc'], 'flat')})


# ---------------------------------------------------------------------------
# {2: 'D', 4: 'E', 6: 'F#', 7: 'G', 9: 'A', 11: 'B', 1: 'C#'}


# ---------------------------------------------------------------------------
# 2. “Loss to key” (unchanged from JS – just literal translation)
# ---------------------------------------------------------------------------

MAJ_DEG = {0, 2, 4, 5, 7, 9, 11}
MIN_DEG = {0, 2, 3, 5, 7, 8, 10}

WEIGHT_MAJOR = [  # pc 0-11
    .15, .5, .3, .4, .2, .2, .5, .3, .4, .2, .4, .2
]
WEIGHT_MINOR = [
    .15, .5, .3, .2, .4, .2, .5, .3, .2, .4, .2, .4
]


def loss(pitches: List[int], key: dict) -> float:
    """
    Cumulative 'penalty' of the set `pitches` (MIDI numbers or any integers)
    against `key` (use records from KEYS).
    """
    tonic   = key["pc"]
    allowed = MAJ_DEG if key["mode"] == "M" else MIN_DEG
    weight  = WEIGHT_MAJOR if key["mode"] == "M" else WEIGHT_MINOR

    miss = 0.0
    for p in pitches:
        pc  = (p - tonic) % 12
        miss += weight[pc]              # penalise any chromatic tone
        # if pc not in allowed: miss += weight[pc]  # original, stricter rule
    return miss


# ---------------------------------------------------------------------------
# 3.  Spelling a diatonic scale-degree inside a tonality
# ---------------------------------------------------------------------------

# helpers -------------------------------------------------------------

NATURAL_PCS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
LETTERS     = ["C", "D", "E", "F", "G", "A", "B"]
MAJ_PATTERN = [0, 2, 4, 5, 7, 9, 11]          # W-W-H-W-W-W-H
MIN_PATTERN = [0, 2, 3, 5, 7, 8, 10]          # natural minor


def _parse_key_name(name: str) -> Tuple[str, int]:
    """
    'F##'  -> ('F', +2)      'Bb' -> ('B', -1)     'C' -> ('C', 0)
    Works with German 'H' == B-natural too.
    """
    if not name:
        raise ValueError("empty key name")

    letter = name[0].upper()
    if letter == "H":                    # accept German H for B-natural
        letter = "B"

    accidentals = name[1:]
    offset = accidentals.count("#") - accidentals.count("b")

    if letter not in NATURAL_PCS:
        raise ValueError(f"Unrecognised note letter {letter}")

    return letter, offset % 12


def _accidental_string(diff: int) -> str:
    """0 -> '', 1 -> '#', 2 -> '##', 11 -> 'b', 10 -> 'bb', …"""
    if diff == 0:
        return ""
    if diff <= 6:                      # raise with sharps
        return "#" * diff
    return "b" * (12 - diff)           # lower with flats


def diatonic_note_name(tonality: str, degree: int) -> str:
    """
    Spell the *diatonic* scale-degree 0-6 (tonic = 0) inside `tonality`.

        diatonic_note_name('D major', 6)   -> 'C#'
        diatonic_note_name('F minor', 3)   -> 'Bb'

    `tonality` may be written as
        'C', 'C major', 'A minor', 'F#', 'Bb minor', 'es minor', …
    The accidental parsing follows English notation (#, b).
    """
    if degree not in range(7):
        raise ValueError("degree must be 0-6 (tonic .. leading tone)")

    # split "name + optional mode"
    parts = tonality.strip().split()
    root_token = parts[0]
    mode_token = parts[1] if len(parts) > 1 else ("minor" if root_token.islower() else "major")
    mode = "M" if mode_token.lower().startswith("maj") else "m"

    root_letter, root_offset = _parse_key_name(root_token)
    tonic_pc = (NATURAL_PCS[root_letter] + root_offset) % 12
    pattern  = MAJ_PATTERN if mode == "M" else MIN_PATTERN

    # target pitch-class for this scale degree
    target_pc = (tonic_pc + pattern[degree]) % 12

    # which letter should it be (diatonic sequence)
    letter_idx  = (LETTERS.index(root_letter) + degree) % 7
    letter_name = LETTERS[letter_idx]
    natural_pc  = NATURAL_PCS[letter_name]

    diff = (target_pc - natural_pc) % 12          # 0..11
    return letter_name + _accidental_string(diff)

def name_pitch_by_context(pitch: int, context: List[int]) -> str:
    """
    Given a pitch (MIDI number or chromatic int), return its best enharmonic
    name using the best-fitting tonality for the surrounding context.

    The pitch must be diatonic in the selected key.
    """
    pc = pitch % 12
    best_key = None
    best_loss = (float("inf"), 0)

    for key in KEYS:
        if pc not in key["diatonic"]:
            continue
        l = (loss(context, key), key['acc'])
        if l < best_loss:
            best_loss = l
            best_key = key

    if best_key is None:
        raise ValueError(f"Cannot find suitable tonality where pitch {pc} is diatonic.")
    # print(best_key)
    return best_key["diatonic"][pc]

# # quick self-tests ----------------------------------------------------
if __name__ == "__main__":
    # quick sanity check ---------------------------------------------------------
    Dmaj = next(k for k in KEYS if k['name'] == 'Es' and k['mode'] == 'M')
    logger.info(Dmaj['diatonic'])
    logger.info(KEYS[0])