"""Bar construction, deterministic boundary quantization and note splitting."""
from __future__ import annotations

import bisect
import math

from .meter import bar_ticks
from .midi_events import SourceNote


def build_bars(segments: list[dict], phases: list[int | None], end_tick: int, ppq: int) -> list[int]:
    bars = {0}
    for index, segment in enumerate(segments):
        if segment["status"] != "recognized":
            continue
        start = segment["startTick"]
        end = segments[index + 1]["startTick"] if index + 1 < len(segments) else end_tick
        phase = phases[index] if phases[index] is not None else start
        length = bar_ticks(ppq, segment["numerator"], segment["denominator"])
        if phase > start and phase < end:
            bars.add(phase)
        tick = phase
        while tick < start:
            tick += length
        while tick < end:
            bars.add(tick)
            tick += length
    return sorted(tick for tick in bars if 0 <= tick < end_tick)


def _nearest(tick: int, origin: int, step: int, *, is_end: bool) -> int:
    quotient = (tick - origin) / step
    lower = origin + math.floor(quotient) * step
    upper = lower + step
    lower_distance, upper_distance = abs(tick - lower), abs(upper - tick)
    if lower_distance < upper_distance:
        return lower
    if upper_distance < lower_distance:
        return upper
    return upper if is_end else lower


def quantize_notes(notes: list[SourceNote], bars: list[int], end_tick: int, ppq: int) -> list[dict]:
    output: list[dict] = []
    step = ppq // 4
    for note in notes:
        start_bar = max(0, bisect.bisect_right(bars, note.sourceStartTick) - 1)
        end_lookup = note.sourceEndTick - 1 if note.sourceEndTick in bars else note.sourceEndTick
        end_bar = max(0, bisect.bisect_right(bars, end_lookup) - 1)
        start = max(bars[start_bar], _nearest(note.sourceStartTick, bars[start_bar], step, is_end=False))
        last_limit = bars[end_bar + 1] if end_bar + 1 < len(bars) else end_tick
        end = min(last_limit, _nearest(note.sourceEndTick, bars[end_bar], step, is_end=True))
        if end <= start:
            end = min(end_tick, start + step)
        if end <= start and start == end_tick:
            start = max(bars[start_bar], start - step)
        if end <= start:
            raise ValueError("Quantized duration is not positive")
        hand = "right" if note.pitch >= 60 else "left"
        boundaries = [tick for tick in bars if start < tick < end]
        points = [start, *boundaries, end]
        count = len(points) - 1
        for index, (segment_start, segment_end) in enumerate(zip(points, points[1:])):
            if count == 1:
                role = "single"
            elif index == 0:
                role = "start"
            elif index == count - 1:
                role = "end"
            else:
                role = "middle"
            bar_index = max(0, bisect.bisect_right(bars, segment_start) - 1)
            output.append({
                "p": note.pitch,
                "start": segment_start,
                "dur": segment_end - segment_start,
                "vel": note.velocity,
                "enabled": True,
                "sourceStartTick": note.sourceStartTick,
                "sourceEndTick": note.sourceEndTick,
                "quantizedStartTick": segment_start,
                "quantizedEndTick": segment_end,
                "barIndex": bar_index,
                "barOffsetTick": segment_start - bars[bar_index],
                "sourceNoteId": note.sourceNoteId,
                "hand": hand,
                "tieSegment": role,
            })
    return output


def preserve_unquantized(notes: list[SourceNote]) -> list[dict]:
    return [{
        "p": note.pitch,
        "start": note.sourceStartTick,
        "dur": note.duration,
        "vel": note.velocity,
        "enabled": True,
        "sourceStartTick": note.sourceStartTick,
        "sourceEndTick": note.sourceEndTick,
        "quantizedStartTick": None,
        "quantizedEndTick": None,
        "barIndex": None,
        "barOffsetTick": None,
        "sourceNoteId": note.sourceNoteId,
        "hand": "right" if note.pitch >= 60 else "left",
        "tieSegment": "single",
    } for note in notes]
