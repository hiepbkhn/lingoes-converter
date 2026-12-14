"""Exception hierarchy and exit-code mapping."""

from __future__ import annotations

from typing import Optional


class Ld2Error(Exception):
    """Base class for expected, user-facing errors."""

    exit_code = 1

    def __init__(self, message: str, hint: Optional[str] = None) -> None:
        super().__init__(message)
        self.hint = hint


class Ld2FormatError(Ld2Error):
    """Structural corruption in the LD2 container."""

    exit_code = 2


class UnsupportedLd2Error(Ld2Error):
    """Valid-looking input that this version cannot convert."""

    exit_code = 2


class EncodingError(Ld2Error):
    """Encoding detection or strict decoding failed."""

    exit_code = 3


class OutputError(Ld2Error):
    """Output path, permissions, I/O, or validation failure."""

    exit_code = 4
