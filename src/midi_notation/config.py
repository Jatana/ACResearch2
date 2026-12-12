"""Protocol configuration loading and exact decimal rounding."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "protocol" / "v1" / "config.json"


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path) if path is not None else DEFAULT_CONFIG
    with config_path.open(encoding="utf-8") as stream:
        return json.load(stream)


def round12(value: float) -> float:
    quantum = Decimal("0.000000000001")
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_EVEN))
