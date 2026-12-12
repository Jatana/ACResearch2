#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PYTHON_VERSION=3.13.18
LILYPOND_VERSION=2.26.0
LILYPOND_ARCHIVE=lilypond-2.26.0-darwin-arm64.tar.gz
LILYPOND_SHA256=18ffc454fef3753c26a015d95a3c232f89b22f052b897c046e0198740a1221be
LILYPOND_URL=https://gitlab.com/lilypond/lilypond/-/releases/v2.26.0/downloads/$LILYPOND_ARCHIVE

if ! command -v brew >/dev/null 2>&1; then
    echo "Homebrew is required. Install it from https://brew.sh and rerun this script." >&2
    exit 2
fi

if ! command -v pyenv >/dev/null 2>&1; then
    brew install pyenv
fi

PROJECT_PYENV_ROOT=${PROJECT_PYENV_ROOT:-"$ROOT/.pyenv-v1"}
export PYENV_ROOT=$PROJECT_PYENV_ROOT
export PATH="$(pyenv root)/bin:$PATH"
pyenv install -s "$PYTHON_VERSION"

PYTHON_BIN="$PROJECT_PYENV_ROOT/versions/$PYTHON_VERSION/bin/python"
"$PYTHON_BIN" -m venv "$ROOT/.venv-v1"
"$ROOT/.venv-v1/bin/python" -m pip install --require-hashes -r "$ROOT/requirements-v1.txt"

mkdir -p "$ROOT/.tools"
ARCHIVE_PATH="$ROOT/.tools/$LILYPOND_ARCHIVE"
if [ ! -f "$ARCHIVE_PATH" ]; then
    curl --fail --location --retry 3 --output "$ARCHIVE_PATH.part" "$LILYPOND_URL"
    mv "$ARCHIVE_PATH.part" "$ARCHIVE_PATH"
fi
ACTUAL_SHA256=$(shasum -a 256 "$ARCHIVE_PATH" | awk '{print $1}')
if [ "$ACTUAL_SHA256" != "$LILYPOND_SHA256" ]; then
    echo "LilyPond archive checksum mismatch: $ACTUAL_SHA256" >&2
    exit 2
fi
tar -xzf "$ARCHIVE_PATH" -C "$ROOT/.tools"

"$ROOT/.venv-v1/bin/python" "$ROOT/scripts/capture_environment_v1.py" \
    --lilypond "$ROOT/.tools/lilypond-$LILYPOND_VERSION/bin/lilypond"
