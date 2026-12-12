"""Meter-candidate scoring for protocol v1."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import math
from typing import Iterable

from .config import load_config, round12
from .midi_events import SourceNote


METER_ORDER = ((2, 4), (3, 4), (4, 4), (6, 8), (9, 8), (12, 8))


@dataclass(frozen=True, slots=True)
class Candidate:
    numerator: int
    denominator: int
    phaseTick: int
    onsetError: float
    accentError: float
    totalError: float
    uniqueOnsets: int
    fullBars: int

    def public(self) -> dict:
        return {
            "numerator": self.numerator,
            "denominator": self.denominator,
            "phaseTick": self.phaseTick,
            "onsetError": self.onsetError,
            "accentError": self.accentError,
            "totalError": self.totalError,
            "uniqueOnsets": self.uniqueOnsets,
            "fullBars": self.fullBars,
        }


@dataclass(slots=True)
class PreparedSegment:
    notes: tuple[SourceNote, ...]
    onset_ticks: tuple[int, ...]
    boundaries: tuple[int, ...]
    accents: dict[int, float]
    maximum_accent: float
    grid_steps: dict[tuple[int, int], int]


def bar_ticks(ppq: int, numerator: int, denominator: int) -> int:
    return ppq * numerator * 4 // denominator


def beat_ticks(ppq: int, denominator: int) -> int:
    return ppq if denominator == 4 else ppq * 3 // 2


def accent_profile(numerator: int, denominator: int) -> tuple[float, ...]:
    count = numerator if denominator == 4 else numerator // 3
    if count == 2:
        return (1.0, 0.5)
    if count == 3:
        return (1.0, 0.5, 0.5)
    return (1.0, 0.5, 0.75, 0.5)


def _distance_to_grid(tick: int, origin: int, step: int) -> int:
    remainder = (tick - origin) % step
    return min(remainder, step - remainder)


def choose_grid(
    boundaries: Iterable[int], bar_start: int, ppq: int, config: dict | None = None
) -> int:
    cfg = config or load_config()
    straight = ppq // 4
    triplet = ppq // 3
    straight_error = sum(_distance_to_grid(tick, bar_start, straight) / (straight / 2) for tick in boundaries)
    triplet_error = sum(_distance_to_grid(tick, bar_start, triplet) / (triplet / 2) for tick in boundaries)
    if straight_error > 0 and triplet_error <= cfg["thresholds"]["tripletGridMaxErrorRatio"] * straight_error:
        return triplet
    return straight


def _onset_accents(notes: list[SourceNote], ppq: int) -> dict[int, float]:
    accents: dict[int, float] = {}
    for note in notes:
        value = (note.velocity / 127) * min(note.duration / ppq, 1)
        accents[note.sourceStartTick] = accents.get(note.sourceStartTick, 0.0) + value
    return accents


def _prepare_segment(
    notes: list[SourceNote],
    ppq: int,
    start_tick: int,
    end_tick: int,
    selected_notes: list[SourceNote] | None = None,
) -> PreparedSegment:
    selected = (
        selected_notes
        if selected_notes is not None
        else [
            note
            for note in notes
            if start_tick <= note.sourceStartTick < end_tick
        ]
    )
    onset_ticks = tuple(sorted({note.sourceStartTick for note in selected}))
    boundaries = tuple(
        sorted(
            value
            for note in selected
            for value in (note.sourceStartTick, note.sourceEndTick)
            if start_tick <= value <= end_tick
        )
    )
    accents = _onset_accents(selected, ppq)
    return PreparedSegment(
        notes=tuple(selected),
        onset_ticks=onset_ticks,
        boundaries=boundaries,
        accents=accents,
        maximum_accent=max(accents.values(), default=0.0),
        grid_steps={},
    )


def score_phase(
    notes: list[SourceNote],
    ppq: int,
    start_tick: int,
    end_tick: int,
    numerator: int,
    denominator: int,
    phase_tick: int,
    config: dict | None = None,
    *,
    prepared: PreparedSegment | None = None,
) -> Candidate:
    cfg = config or load_config()
    prepared = prepared or _prepare_segment(notes, ppq, start_tick, end_tick)
    onset_ticks = prepared.onset_ticks
    bar_length = bar_ticks(ppq, numerator, denominator)
    full_bars = max(0, (end_tick - phase_tick) // bar_length)

    onset_values: list[float] = []
    for onset in onset_ticks:
        bar_index = math.floor((onset - phase_tick) / bar_length)
        current_bar = phase_tick + bar_index * bar_length
        # Grid choice is local to this bar. An ending exactly on its right
        # boundary may also appear in the next bar's slice, but its distance
        # is zero for both supported grids and cannot change the decision.
        grid_key = (current_bar, bar_length)
        step = prepared.grid_steps.get(grid_key)
        if step is None:
            bar_end = current_bar + bar_length
            left = bisect_left(prepared.boundaries, current_bar)
            right = bisect_right(prepared.boundaries, bar_end)
            bar_boundaries = prepared.boundaries[left:right]
            step = choose_grid(bar_boundaries, current_bar, ppq, cfg)
            prepared.grid_steps[grid_key] = step
        onset_values.append(_distance_to_grid(onset, current_bar, step) / (step / 2))
    onset_error = sum(onset_values) / len(onset_values) if onset_values else 1.0

    beat_length = beat_ticks(ppq, denominator)
    profile = accent_profile(numerator, denominator)
    first_beat = math.ceil((start_tick - phase_tick) / beat_length)
    last_beat = math.ceil((end_tick - phase_tick) / beat_length)
    beat_count = max(0, last_beat - first_beat)
    observed: dict[int, float] = {}
    for onset, accent in prepared.accents.items():
        if beat_count == 0:
            continue
        # Round to the nearest absolute beat index. Subtracting one before the
        # integer division makes an exact half-beat choose the earlier beat,
        # including for negative offsets. Clamp at the segment edges because
        # the reference implementation chooses among in-segment beats only.
        delta = onset - phase_tick
        absolute_index = (2 * delta + beat_length - 1) // (2 * beat_length)
        absolute_index = min(
            max(absolute_index, first_beat),
            last_beat - 1,
        )
        local_index = absolute_index - first_beat
        observed[local_index] = observed.get(local_index, 0.0) + (
            accent / prepared.maximum_accent
            if prepared.maximum_accent
            else 0.0
        )
    accent_error = (
        sum(
            abs(
                observed.get(index, 0.0)
                - profile[(first_beat + index) % len(profile)]
            )
            for index in range(beat_count)
        )
        / beat_count
        if beat_count
        else 1.0
    )
    bounded_onset_error = min(1.0, onset_error)
    bounded_accent_error = min(1.0, accent_error)
    public_onset_error = round12(bounded_onset_error)
    public_accent_error = round12(bounded_accent_error)
    total = (
        cfg["errorWeights"]["onset"] * bounded_onset_error
        + cfg["errorWeights"]["accent"] * bounded_accent_error
    )
    return Candidate(
        numerator=numerator,
        denominator=denominator,
        phaseTick=phase_tick,
        onsetError=public_onset_error,
        accentError=public_accent_error,
        totalError=round12(min(1.0, total)),
        uniqueOnsets=len(onset_ticks),
        fullBars=full_bars,
    )


def score_segment(
    notes: list[SourceNote],
    ppq: int,
    start_tick: int,
    end_tick: int,
    *,
    initial: bool,
    config: dict | None = None,
    selected_notes: list[SourceNote] | None = None,
    maximum_initial_phases: int | None = None,
) -> tuple[dict, float, int | None]:
    cfg = config or load_config()
    prepared = _prepare_segment(
        notes,
        ppq,
        start_tick,
        end_tick,
        selected_notes=selected_notes,
    )
    onset_ticks = prepared.onset_ticks
    candidates: list[Candidate] = []
    rejected: list[dict] = []
    for numerator, denominator in METER_ORDER:
        length = bar_ticks(ppq, numerator, denominator)
        phases = [start_tick]
        if initial:
            phases += [tick for tick in onset_ticks if start_tick < tick < min(end_tick, start_tick + length)]
        phases = sorted(set(phases))
        if maximum_initial_phases is not None and len(phases) > maximum_initial_phases:
            strongest = sorted(
                phases,
                key=lambda tick: (-prepared.accents.get(tick, 0.0), tick),
            )[:maximum_initial_phases]
            phases = sorted(strongest)
        maximum_full_bars = max(
            max(0, (end_tick - phase) // length)
            for phase in phases
        )
        if len(onset_ticks) < cfg["minimums"]["uniqueOnsets"]:
            rejected.append({"numerator": numerator, "denominator": denominator, "reason": "insufficient_onsets", "uniqueOnsets": len(onset_ticks), "fullBars": maximum_full_bars})
            continue
        if maximum_full_bars < cfg["minimums"]["fullBars"]:
            rejected.append({"numerator": numerator, "denominator": denominator, "reason": "insufficient_full_bars", "uniqueOnsets": len(onset_ticks), "fullBars": maximum_full_bars})
            continue
        scored = [
            score_phase(
                notes,
                ppq,
                start_tick,
                end_tick,
                numerator,
                denominator,
                phase,
                cfg,
                prepared=prepared,
            )
            for phase in phases
        ]
        best = min(
            scored,
            key=lambda candidate: (candidate.totalError, candidate.phaseTick),
        )
        candidates.append(best)

    ordered = sorted(candidates, key=lambda item: (item.totalError, METER_ORDER.index((item.numerator, item.denominator)), item.phaseTick))
    public_candidates = [candidate.public() for pair in METER_ORDER for candidate in candidates if (candidate.numerator, candidate.denominator) == pair]
    if len(ordered) >= 2:
        first, second = ordered[:2]
        confidence = 0.0 if second.totalError <= 0 else (second.totalError - first.totalError) / second.totalError
        if confidence >= cfg["thresholds"]["recognitionRelativeGap"] and first.totalError != second.totalError:
            segment = {"startTick": start_tick, "status": "recognized", "numerator": first.numerator, "denominator": first.denominator, "confidence": round12(confidence)}
            return segment, first.totalError, first.phaseTick
    segment = {"startTick": start_tick, "status": "ambiguous", "numerator": None, "denominator": None, "confidence": 0, "candidates": public_candidates, "rejectedCandidates": rejected}
    error = ordered[0].totalError if ordered else 1.0
    return segment, error, None
