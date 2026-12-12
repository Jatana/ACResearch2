"""ASAP timing conversion, monotone matching, and metric helpers."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN
import math
from typing import Iterable

from .meter import bar_ticks, beat_ticks
from .midi_events import MidiEvent


@dataclass(frozen=True, slots=True)
class TempoSegment:
    start_tick: int
    start_seconds: Decimal
    microseconds_per_beat: int


def build_tempo_map(events: Iterable[MidiEvent], ppq: int) -> list[TempoSegment]:
    """Build a piecewise-linear tick/second map from MIDI tempo events."""
    if ppq <= 0:
        raise ValueError("ppq must be positive")
    segments = [TempoSegment(0, Decimal(0), 500_000)]
    for event in sorted(events, key=lambda item: (item.tick, item.track, item.order)):
        if event.type != "set_tempo" or event.tempo is None:
            continue
        previous = segments[-1]
        elapsed_ticks = event.tick - previous.start_tick
        if elapsed_ticks < 0:
            raise ValueError("tempo events are not ordered")
        elapsed_seconds = (
            Decimal(elapsed_ticks)
            * Decimal(previous.microseconds_per_beat)
            / Decimal(1_000_000 * ppq)
        )
        replacement = TempoSegment(
            event.tick,
            previous.start_seconds + elapsed_seconds,
            event.tempo,
        )
        if event.tick == previous.start_tick:
            segments[-1] = replacement
        else:
            segments.append(replacement)
    return segments


def seconds_to_tick(seconds: float | str | Decimal, ppq: int, tempo_map: list[TempoSegment]) -> int:
    """Convert seconds to ticks with round-half-to-even semantics."""
    value = seconds if isinstance(seconds, Decimal) else Decimal(str(seconds))
    if value < 0:
        raise ValueError("annotation time must be nonnegative")
    starts = [segment.start_seconds for segment in tempo_map]
    index = max(0, bisect_right(starts, value) - 1)
    segment = tempo_map[index]
    tick = Decimal(segment.start_tick) + (
        (value - segment.start_seconds)
        * Decimal(1_000_000 * ppq)
        / Decimal(segment.microseconds_per_beat)
    )
    return int(tick.to_integral_value(rounding=ROUND_HALF_EVEN))


def times_to_ticks(values: Iterable[float], ppq: int, tempo_map: list[TempoSegment]) -> list[int]:
    return [seconds_to_tick(value, ppq, tempo_map) for value in values]


def monotone_match(
    predicted: Iterable[int], references: Iterable[int], tolerance: int
) -> list[tuple[int, int, int]]:
    """Maximize monotone one-to-one pairs, then minimize total absolute error."""
    if tolerance < 0:
        raise ValueError("tolerance must be nonnegative")
    predictions = sorted(predicted)
    targets = sorted(references)
    if not predictions or not targets:
        return []

    states: list[tuple[int, int, int, int, int]] = []
    # state = (count, total_error, prediction_index, reference_index, previous_state)
    tree = [-1] * (len(targets) + 1)

    def better(left: int, right: int) -> int:
        if left < 0:
            return right
        if right < 0:
            return left
        left_state, right_state = states[left], states[right]
        left_rank = (-left_state[0], left_state[1], left_state[2], left_state[3], left)
        right_rank = (-right_state[0], right_state[1], right_state[2], right_state[3], right)
        return left if left_rank <= right_rank else right

    def query(position: int) -> int:
        best = -1
        while position > 0:
            best = better(best, tree[position])
            position -= position & -position
        return best

    def update(position: int, state_index: int) -> None:
        while position < len(tree):
            tree[position] = better(tree[position], state_index)
            position += position & -position

    for prediction_index, tick in enumerate(predictions):
        lower = bisect_left(targets, tick - tolerance)
        upper = bisect_right(targets, tick + tolerance)
        pending: list[tuple[int, int]] = []
        for reference_index in range(lower, upper):
            previous = query(reference_index)
            previous_count = states[previous][0] if previous >= 0 else 0
            previous_error = states[previous][1] if previous >= 0 else 0
            state_index = len(states)
            states.append(
                (
                    previous_count + 1,
                    previous_error + abs(tick - targets[reference_index]),
                    prediction_index,
                    reference_index,
                    previous,
                )
            )
            pending.append((reference_index + 1, state_index))
        for position, state_index in pending:
            update(position, state_index)

    current = query(len(targets))
    pairs: list[tuple[int, int, int]] = []
    while current >= 0:
        _, _, prediction_index, reference_index, previous = states[current]
        predicted_tick = predictions[prediction_index]
        reference_tick = targets[reference_index]
        pairs.append((predicted_tick, reference_tick, abs(predicted_tick - reference_tick)))
        current = previous
    pairs.reverse()
    return pairs


def nearest_rank(values: Iterable[int], percentile: float) -> int | None:
    ordered = sorted(values)
    if not ordered:
        return None
    if not 0 < percentile <= 1:
        raise ValueError("percentile must be in (0, 1]")
    return ordered[math.ceil(percentile * len(ordered)) - 1]


def matching_metrics(
    predicted: Iterable[int], references: Iterable[int], tolerance: int
) -> tuple[dict, list[int]]:
    predictions = list(predicted)
    targets = list(references)
    pairs = monotone_match(predictions, targets, tolerance)
    errors = [error for _, _, error in pairs]
    true_positive = len(pairs)
    false_positive = len(predictions) - true_positive
    false_negative = len(targets) - true_positive
    precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0
    recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
    return (
        {
            "TP": true_positive,
            "FP": false_positive,
            "FN": false_negative,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "meanAbsoluteErrorTicks": sum(errors) / len(errors) if errors else None,
            "p95AbsoluteErrorTicks": nearest_rank(errors, 0.95),
        },
        errors,
    )


def partition_predictions(
    predictions: Iterable[int], special_references: Iterable[int], tolerance: int
) -> tuple[list[int], list[int]]:
    """Separate predictions close to bR references from the regular aggregate."""
    special = sorted(special_references)
    regular_predictions: list[int] = []
    special_predictions: list[int] = []
    for tick in sorted(predictions):
        index = bisect_left(special, tick - tolerance)
        if index < len(special) and special[index] <= tick + tolerance:
            special_predictions.append(tick)
        else:
            regular_predictions.append(tick)
    return regular_predictions, special_predictions


def _meter_at(document: dict, tick: int) -> tuple[int, int] | None:
    segments = document.get("meterSegments", [])
    starts = [segment["startTick"] for segment in segments]
    index = bisect_right(starts, tick) - 1
    if index < 0 or segments[index].get("status") != "recognized":
        return None
    return segments[index]["numerator"], segments[index]["denominator"]


def predicted_beats(document: dict) -> tuple[list[int], list[int]]:
    """Build beat and downbeat ticks from a fully recognized document."""
    if document.get("status") != "recognized":
        return [], []
    bars = document.get("barsTicks", [])
    if not bars:
        return [], []
    ppq = document["ppq"]
    end_tick = document["endTick"]
    beat_values: set[int] = set()
    downbeat_values: list[int] = []

    first_meter = _meter_at(document, 0)
    first_is_partial = False
    if first_meter is not None and len(bars) > 1:
        first_is_partial = bars[1] - bars[0] < bar_ticks(ppq, *first_meter)

    for index, start in enumerate(bars):
        stop = bars[index + 1] if index + 1 < len(bars) else end_tick
        meter = _meter_at(document, start)
        if meter is None or stop <= start:
            continue
        step = beat_ticks(ppq, meter[1])
        if index == 0 and first_is_partial:
            tick = stop - step
            while tick >= start:
                beat_values.add(tick)
                tick -= step
        else:
            tick = start
            while tick < stop:
                beat_values.add(tick)
                tick += step
        if not (index == 0 and first_is_partial):
            downbeat_values.append(start)
    return sorted(beat_values), downbeat_values


def parse_meter(value: object) -> tuple[int, int]:
    if not isinstance(value, list) or not value or not isinstance(value[0], str):
        raise ValueError(f"invalid ASAP time signature: {value!r}")
    numerator_text, denominator_text = value[0].split("/", 1)
    return int(numerator_text), int(denominator_text)


def reference_meter_segments(
    values: dict[str, object], ppq: int, tempo_map: list[TempoSegment]
) -> list[tuple[int, tuple[int, int]]]:
    ordered = sorted(
        ((seconds_to_tick(time, ppq, tempo_map), parse_meter(value)) for time, value in values.items()),
        key=lambda item: item[0],
    )
    if not ordered:
        return []
    return [(0, ordered[0][1]), *ordered[1:]]


def meter_accuracy_counts(
    document: dict | None,
    reference_beats: Iterable[int],
    reference_segments: list[tuple[int, tuple[int, int]]],
) -> tuple[int, int]:
    if not reference_segments:
        return 0, 0
    starts = [item[0] for item in reference_segments]
    correct = 0
    total = 0
    for tick in reference_beats:
        reference_index = max(0, bisect_right(starts, tick) - 1)
        expected = reference_segments[reference_index][1]
        actual = _meter_at(document, tick) if document is not None else None
        total += 1
        correct += actual == expected
    return correct, total
