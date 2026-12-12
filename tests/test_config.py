import json
import unittest
from pathlib import Path


EXPECTED_CONFIG = {
    "protocolVersion": "1",
    "meters": [
        {"numerator": 2, "denominator": 4},
        {"numerator": 3, "denominator": 4},
        {"numerator": 4, "denominator": 4},
        {"numerator": 6, "denominator": 8},
        {"numerator": 9, "denominator": 8},
        {"numerator": 12, "denominator": 8},
    ],
    "errorWeights": {
        "onset": 0.5,
        "accent": 0.5,
    },
    "thresholds": {
        "tripletGridImprovement": 0.2,
        "tripletGridMaxErrorRatio": 0.8,
        "recognitionRelativeGap": 0.1,
    },
    "meterChangePenalty": 0.05,
    "segmentationSearch": {
        "exactMaximumOnsets": 96,
        "windowOnsets": 96,
        "windowStrideOnsets": 64,
        "windowMinimumQuarterNotes": 12,
        "minimumStableWindows": 2,
        "maximumCandidateBoundaries": 24,
        "maximumInitialPhases": 1,
        "boundaryRefinementOnsets": 32,
        "boundaryRefinementCoarseStride": 2,
        "boundaryRefinementFineRadius": 4,
    },
    "minimums": {
        "uniqueOnsets": 4,
        "fullBars": 2,
    },
    "grids": {
        "straight": {
            "fraction": "1/16",
            "ticksPerStep": "ppq/4",
        },
        "triplet": {
            "fraction": "1/12",
            "ticksPerStep": "ppq/3",
        },
    },
    "serialization": {
        "decimalPlaces": 12,
        "halfwayRounding": "toEven",
        "comparisonAbsoluteTolerance": 1e-12,
    },
    "tieBreaks": {
        "eventOrdering": ["tick", "track", "order"],
        "noteOrdering": [
            "sourceStartTick",
            "track",
            "order",
            "channel",
            "note",
        ],
        "gridSelection": {
            "thresholdComparison": "lessThanOrEqual",
            "zeroError": "straight",
            "equalError": "straight",
        },
        "accentAssignment": {
            "equalDistance": "earlierBeat",
        },
        "phaseSelection": ["lowerError", "lowerPhaseTick"],
        "recognition": {
            "thresholdComparison": "greaterThanOrEqual",
            "equalErrors": "ambiguous",
            "secondErrorZero": "ambiguous",
            "belowThreshold": "ambiguous",
        },
        "segmentation": [
            "fewerSegments",
            "lexicographicallyEarlierBoundaries",
            "meterOrder",
            "ambiguousAfterAllMeters",
        ],
        "quantization": {
            "startEqualDistance": "earlierGridNode",
            "endEqualDistance": "laterGridNode",
            "endOnRightBarBoundary": "previousBarGrid",
            "zeroDuration": "moveEndToNextGridNode",
            "finalStartEqualsEndTick": "moveStartToPreviousGridNodeOrBarStart",
        },
    },
}


class TestProtocolV1Config(unittest.TestCase):
    def test_every_value_matches_reference(self):
        config_path = (
            Path(__file__).resolve().parents[1] / "protocol" / "v1" / "config.json"
        )
        with config_path.open(encoding="utf-8") as config_file:
            actual = json.load(config_file)

        self.maxDiff = None
        self.assertEqual(actual, EXPECTED_CONFIG)


if __name__ == "__main__":
    unittest.main()
