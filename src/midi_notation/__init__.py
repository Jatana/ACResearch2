"""MIDI notation protocol v1."""

from .converter import convert_midi
from .validation import ValidationError, validate_document, validate_protocol_summary

__all__ = ["ValidationError", "convert_midi", "validate_document", "validate_protocol_summary"]
__version__ = "1.0.0"
