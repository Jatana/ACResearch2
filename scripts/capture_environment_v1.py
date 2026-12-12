#!/usr/bin/env python3
"""Capture the installed protocol-v1 runtime environment."""
from __future__ import annotations

import argparse
from importlib.metadata import version
import json
import platform
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def command(*args: str) -> str:
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lilypond", type=Path, required=True)
    args = parser.parse_args()

    lilypond_version = command(str(args.lilypond), "--version").splitlines()[0]
    environment = {
        "capturedOn": __import__("datetime").date.today().isoformat(),
        "platform": {
            "os": "macOS",
            "version": platform.mac_ver()[0],
            "build": command("sw_vers", "-buildVersion"),
            "architecture": platform.machine(),
        },
        "python": {"required": "3.13.18", "validationRuntime": platform.python_version()},
        "packages": {
            package: version(package)
            for package in ("mido", "jsonschema", "pypdf")
        },
        "lilypond": {"version": "2.26.0", "versionString": lilypond_version},
    }
    destination = ROOT / "protocol/v1/environment.json"
    destination.write_text(
        json.dumps(environment, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
