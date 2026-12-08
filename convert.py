"""Конвертация фортепианного MIDI в редактируемые ноты MusicXML."""
import argparse
from pathlib import Path

from music21 import converter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("midi", type=Path, help="путь к файлу .mid или .midi")
    args = parser.parse_args()
    if not args.midi.is_file():
        parser.error(f"Файл не найден: {args.midi}")
    if args.midi.suffix.lower() not in {".mid", ".midi"}:
        parser.error("Выбери файл с расширением .mid или .midi")
    output = args.midi.with_suffix(".musicxml")
    score = converter.parse(str(args.midi.resolve()), format="midi")
    score.write("musicxml", fp=output)
    print(f"Открой ноты в MuseScore Studio: {output.resolve()}")


if __name__ == "__main__":
    main()
