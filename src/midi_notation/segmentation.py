"""Deterministic meter segmentation with bounded long-document search."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass

from .config import load_config
from .meter import METER_ORDER, score_segment
from .midi_events import SourceNote


@dataclass(slots=True)
class SegmentationResult:
    segments: list[dict]
    phases: list[int | None]
    cost: float

    @property
    def status(self) -> str:
        recognized = sum(
            segment["status"] == "recognized" for segment in self.segments
        )
        if recognized == len(self.segments):
            return "recognized"
        if recognized:
            return "partial"
        return "ambiguous"


@dataclass(frozen=True, slots=True)
class WindowEvidence:
    center_index: int
    meter: tuple[int, int] | None
    confidence: float


def _meter_rank(segments: list[dict]) -> tuple[int, ...]:
    return tuple(
        METER_ORDER.index((segment["numerator"], segment["denominator"]))
        if segment["status"] == "recognized"
        else len(METER_ORDER)
        for segment in segments
    )


def _state_rank(
    cost: float,
    segments: list[dict],
    boundary_tuple: tuple[int, ...],
) -> tuple:
    return (
        round(cost, 12),
        len(segments),
        boundary_tuple,
        _meter_rank(segments),
    )


def _score_bounded_boundaries(
    notes: list[SourceNote],
    onsets: list[int],
    ppq: int,
    end_tick: int,
    boundary_onset_indices: list[int],
    config: dict,
    *,
    maximum_initial_phases: int | None = None,
) -> SegmentationResult:
    """Run the protocol DP on a bounded subset of onset boundaries."""
    sorted_notes = sorted(notes, key=lambda note: note.sourceStartTick)
    note_onsets = [note.sourceStartTick for note in sorted_notes]
    total_unique = max(1, len(onsets))
    points = [0, *sorted(set(boundary_onset_indices)), len(onsets)]
    states: dict[
        int,
        tuple[float, list[dict], list[int | None], tuple[int, ...]],
    ] = {0: (0.0, [], [], ())}
    cache: dict[tuple[int, int, bool], tuple[dict, float, int | None]] = {}

    for end_position in range(1, len(points)):
        end_onset_index = points[end_position]
        end = (
            end_tick
            if end_onset_index == len(onsets)
            else onsets[end_onset_index]
        )
        best = None
        for start_position in range(end_position):
            if start_position not in states:
                continue
            start_onset_index = points[start_position]
            start = 0 if start_onset_index == 0 else onsets[start_onset_index]
            unique = end_onset_index - start_onset_index
            if unique == 0:
                continue
            (
                previous_cost,
                previous_segments,
                previous_phases,
                previous_boundaries,
            ) = states[start_position]
            change_penalty = (
                config["meterChangePenalty"] if previous_segments else 0.0
            )
            # Segment error is non-negative. Once this lower bound is worse
            # than the best complete candidate, meter scoring cannot improve it.
            if (
                best is not None
                and round(previous_cost + change_penalty, 12) > best[0][0]
            ):
                continue
            initial = start_position == 0
            key = (start, end, initial)
            if key not in cache:
                note_start = bisect_left(note_onsets, start)
                note_end = bisect_left(note_onsets, end)
                cache[key] = score_segment(
                    notes,
                    ppq,
                    start,
                    end,
                    initial=initial,
                    config=config,
                    selected_notes=sorted_notes[note_start:note_end],
                    maximum_initial_phases=maximum_initial_phases,
                )
            segment, error, phase = cache[key]
            cost = (
                previous_cost
                + (unique / total_unique) * error
                + change_penalty
            )
            candidate_segments = [*previous_segments, segment]
            candidate_phases = [*previous_phases, phase]
            boundary_tuple = (*previous_boundaries, start)
            rank = _state_rank(cost, candidate_segments, boundary_tuple)
            if best is None or rank < best[0]:
                best = (
                    rank,
                    cost,
                    candidate_segments,
                    candidate_phases,
                    boundary_tuple,
                )
        if best is not None:
            _, cost, segments, phases, boundary_tuple = best
            states[end_position] = (cost, segments, phases, boundary_tuple)

    final_position = len(points) - 1
    if final_position not in states:
        raise ValueError("No segmentation covers [0, endTick)")
    cost, segments, phases, _ = states[final_position]
    return SegmentationResult(segments, phases, cost)


def _exhaustive_segment_document(
    notes: list[SourceNote],
    onsets: list[int],
    ppq: int,
    end_tick: int,
    config: dict,
) -> SegmentationResult:
    return _score_bounded_boundaries(
        notes,
        onsets,
        ppq,
        end_tick,
        list(range(1, len(onsets))),
        config,
        maximum_initial_phases=None,
    )


def _window_evidence(
    notes: list[SourceNote],
    onsets: list[int],
    ppq: int,
    end_tick: int,
    config: dict,
) -> list[WindowEvidence]:
    settings = config["segmentationSearch"]
    window_onsets = settings["windowOnsets"]
    stride = settings["windowStrideOnsets"]
    minimum_ticks = settings["windowMinimumQuarterNotes"] * ppq
    minimum_unique = config["minimums"]["uniqueOnsets"]
    sorted_notes = sorted(notes, key=lambda note: note.sourceStartTick)
    note_onsets = [note.sourceStartTick for note in sorted_notes]
    evidence: list[WindowEvidence] = []

    for start_index in range(
        0,
        len(onsets) - minimum_unique + 1,
        stride,
    ):
        start_tick = 0 if start_index == 0 else onsets[start_index]
        end_index = min(len(onsets), start_index + window_onsets)
        duration_end = bisect_left(
            onsets,
            min(end_tick, start_tick + minimum_ticks),
            lo=start_index + 1,
        )
        end_index = min(len(onsets), max(end_index, duration_end))
        window_end = (
            end_tick if end_index == len(onsets) else onsets[end_index]
        )
        note_start = bisect_left(note_onsets, start_tick)
        note_end = bisect_left(note_onsets, window_end)
        segment, _, _ = score_segment(
            notes,
            ppq,
            start_tick,
            window_end,
            initial=False,
            config=config,
            selected_notes=sorted_notes[note_start:note_end],
        )
        meter = (
            (segment["numerator"], segment["denominator"])
            if segment["status"] == "recognized"
            else None
        )
        center_index = (
            start_index + max(start_index, end_index - 1)
        ) // 2
        evidence.append(
            WindowEvidence(
                center_index=center_index,
                meter=meter,
                confidence=float(segment["confidence"]),
            )
        )
    return evidence


def _smoothed_meters(
    evidence: list[WindowEvidence],
    minimum_stable_windows: int,
) -> list[tuple[int, int] | None]:
    labels = [item.meter for item in evidence]
    if minimum_stable_windows <= 1:
        return labels

    # Bridge short contradictory runs only when both neighbours agree. This
    # removes isolated noise without inventing a meter at a real transition.
    changed = True
    while changed:
        changed = False
        runs: list[tuple[int, int, tuple[int, int] | None]] = []
        start = 0
        for index in range(1, len(labels) + 1):
            if index == len(labels) or labels[index] != labels[start]:
                runs.append((start, index, labels[start]))
                start = index
        for run_index in range(1, len(runs) - 1):
            run_start, run_end, _ = runs[run_index]
            if run_end - run_start >= minimum_stable_windows:
                continue
            left = runs[run_index - 1]
            right = runs[run_index + 1]
            replacement = None
            if left[2] == right[2]:
                replacement = left[2]
            else:
                current_strength = max(
                    item.confidence for item in evidence[run_start:run_end]
                )
                left_strength = max(
                    item.confidence for item in evidence[left[0] : left[1]]
                )
                right_strength = max(
                    item.confidence for item in evidence[right[0] : right[1]]
                )
                if current_strength < max(left_strength, right_strength):
                    replacement = (
                        left[2]
                        if left_strength >= right_strength
                        else right[2]
                    )
            if replacement != labels[run_start]:
                labels[run_start:run_end] = [replacement] * (
                    run_end - run_start
                )
                changed = True
                break
    return labels


def _candidate_boundaries(
    notes: list[SourceNote],
    onsets: list[int],
    ppq: int,
    end_tick: int,
    evidence: list[WindowEvidence],
    labels: list[tuple[int, int] | None],
    config: dict,
) -> list[int]:
    settings = config["segmentationSearch"]
    minimum_stable = settings["minimumStableWindows"]
    minimum_unique = config["minimums"]["uniqueOnsets"]
    transitions: list[
        tuple[float, int, tuple[int, int] | None, tuple[int, int] | None]
    ] = []

    runs: list[tuple[int, int, tuple[int, int] | None]] = []
    start = 0
    for index in range(1, len(labels) + 1):
        if index == len(labels) or labels[index] != labels[start]:
            runs.append((start, index, labels[start]))
            start = index
    for run_index in range(1, len(runs)):
        left = runs[run_index - 1]
        right = runs[run_index]
        if left[1] - left[0] < minimum_stable:
            continue
        if right[1] - right[0] < minimum_stable:
            continue
        left_center = evidence[left[1] - 1].center_index
        right_center = evidence[right[0]].center_index
        boundary = (left_center + right_center) // 2
        if (
            boundary < minimum_unique
            or len(onsets) - boundary < minimum_unique
        ):
            continue
        strength = min(
            max(
                item.confidence
                for item in evidence[left[0] : left[1]]
            ),
            max(
                item.confidence
                for item in evidence[right[0] : right[1]]
            ),
        )
        transitions.append((strength, boundary, left[2], right[2]))

    maximum = settings["maximumCandidateBoundaries"]
    strongest = sorted(
        transitions,
        key=lambda item: (-item[0], item[1]),
    )[:maximum]
    sorted_notes = sorted(notes, key=lambda note: note.sourceStartTick)
    note_onsets = [note.sourceStartTick for note in sorted_notes]

    def refine(
        approximate: int,
        left_meter: tuple[int, int] | None,
        right_meter: tuple[int, int] | None,
    ) -> int:
        radius = settings["boundaryRefinementOnsets"]
        stride = settings["boundaryRefinementCoarseStride"]
        fine_radius = settings["boundaryRefinementFineRadius"]
        low = max(minimum_unique, approximate - radius)
        high = min(len(onsets) - minimum_unique, approximate + radius)
        local_window = settings["windowOnsets"]
        cache: dict[int, tuple] = {}

        def rank(candidate: int) -> tuple:
            if candidate in cache:
                return cache[candidate]
            left_index = max(0, candidate - local_window)
            right_index = min(len(onsets), candidate + local_window)
            left_tick = 0 if left_index == 0 else onsets[left_index]
            boundary_tick = onsets[candidate]
            right_tick = (
                end_tick if right_index == len(onsets) else onsets[right_index]
            )
            left_note_start = bisect_left(note_onsets, left_tick)
            boundary_note = bisect_left(note_onsets, boundary_tick)
            right_note_end = bisect_left(note_onsets, right_tick)
            left_segment, left_error, _ = score_segment(
                notes,
                ppq,
                left_tick,
                boundary_tick,
                initial=True,
                config=config,
                selected_notes=sorted_notes[left_note_start:boundary_note],
                maximum_initial_phases=settings["maximumInitialPhases"],
            )
            right_segment, right_error, _ = score_segment(
                notes,
                ppq,
                boundary_tick,
                right_tick,
                initial=False,
                config=config,
                selected_notes=sorted_notes[boundary_note:right_note_end],
            )
            actual_left = (
                (left_segment["numerator"], left_segment["denominator"])
                if left_segment["status"] == "recognized"
                else None
            )
            actual_right = (
                (right_segment["numerator"], right_segment["denominator"])
                if right_segment["status"] == "recognized"
                else None
            )
            value = (
                int(actual_left != left_meter) + int(actual_right != right_meter),
                round(left_error + right_error, 12),
                abs(candidate - approximate),
                candidate,
            )
            cache[candidate] = value
            return value

        coarse = list(range(low, high + 1, stride))
        if high not in coarse:
            coarse.append(high)
        coarse_best = min(coarse, key=rank)
        fine_low = max(low, coarse_best - fine_radius)
        fine_high = min(high, coarse_best + fine_radius)
        return min(range(fine_low, fine_high + 1), key=rank)

    refined = {
        refine(boundary, left_meter, right_meter)
        for _, boundary, left_meter, right_meter in strongest
    }
    return sorted(refined)


def _windowed_segment_document(
    notes: list[SourceNote],
    onsets: list[int],
    ppq: int,
    end_tick: int,
    config: dict,
) -> SegmentationResult:
    evidence = _window_evidence(notes, onsets, ppq, end_tick, config)
    labels = _smoothed_meters(
        evidence,
        config["segmentationSearch"]["minimumStableWindows"],
    )
    boundaries = _candidate_boundaries(
        notes,
        onsets,
        ppq,
        end_tick,
        evidence,
        labels,
        config,
    )
    return _score_bounded_boundaries(
        notes,
        onsets,
        ppq,
        end_tick,
        boundaries,
        config,
        maximum_initial_phases=config["segmentationSearch"][
            "maximumInitialPhases"
        ],
    )


def segment_document(
    notes: list[SourceNote],
    ppq: int,
    end_tick: int,
    config: dict | None = None,
) -> SegmentationResult:
    cfg = config or load_config()
    if end_tick == 0:
        segment, _, _ = score_segment(
            [],
            ppq,
            0,
            0,
            initial=True,
            config=cfg,
        )
        return SegmentationResult([segment], [None], 1.0)
    onsets = sorted({note.sourceStartTick for note in notes})
    exact_maximum = cfg.get("segmentationSearch", {}).get(
        "exactMaximumOnsets",
        96,
    )
    if len(onsets) <= exact_maximum:
        return _exhaustive_segment_document(
            notes,
            onsets,
            ppq,
            end_tick,
            cfg,
        )
    return _windowed_segment_document(
        notes,
        onsets,
        ppq,
        end_tick,
        cfg,
    )
