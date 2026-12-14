"""Encoding detection and strict decoding for LD2 text regions."""

from __future__ import annotations

import codecs
import unicodedata
from typing import Iterable, List, Optional, Tuple

from .errors import EncodingError

CANDIDATES: Tuple[str, ...] = ("utf-8", "euc-jp", "utf-16-le", "utf-16-be")
SAMPLE_ENTRIES = 500
SAMPLE_MAX_BYTES = 1024 * 1024
_PRIVATE_USE_RATIO = 0.01

_DISPLAY = {
    "utf-8": "UTF-8",
    "utf_8": "UTF-8",
    "euc_jp": "EUC-JP",
    "euc-jp": "EUC-JP",
    "utf-16-le": "UTF-16LE",
    "utf-16-be": "UTF-16BE",
    "utf-16": "UTF-16",
    "ascii": "ASCII",
}


def display_name(encoding: str) -> str:
    """Return a short, human-readable name for a Python codec."""

    try:
        canonical = codecs.lookup(encoding).name
    except LookupError:
        return encoding.upper()
    return _DISPLAY.get(canonical, canonical.upper())


def validate_codec(encoding: str) -> str:
    """Validate a user-supplied codec name and return its canonical form."""

    try:
        return codecs.lookup(encoding).name
    except LookupError:
        raise EncodingError(
            "unknown encoding {!r}".format(encoding),
            hint="Use a Python codec name, for example utf-8 or utf-16-le.",
        )


def _bom_encoding(chunk: bytes) -> Optional[str]:
    if chunk.startswith(codecs.BOM_UTF8):
        return "utf-8"
    if chunk.startswith(codecs.BOM_UTF16_LE):
        return "utf-16-le"
    if chunk.startswith(codecs.BOM_UTF16_BE):
        return "utf-16-be"
    return None


def is_plausible_text(text: str) -> bool:
    """Heuristic check that a decoded string looks like dictionary text."""

    if not text:
        return True
    private = 0
    for char in text:
        code = ord(char)
        if char == "\ufffd":
            return False
        if code < 32:
            if char not in "\t\r\n":
                return False
            continue
        if code == 0x7F:
            return False
        if code in (0xFFFE, 0xFFFF):
            return False
        category = unicodedata.category(char)
        if category == "Cs":
            return False
        if category == "Co":
            private += 1
    return private / len(text) <= _PRIVATE_USE_RATIO


def _sample_chunks(
    chunks: Iterable[bytes], max_entries: int, max_bytes: int
) -> List[bytes]:
    sample: List[bytes] = []
    total = 0
    count = 0
    for chunk in chunks:
        if count >= max_entries or total >= max_bytes:
            break
        if not chunk:
            count += 1
            continue
        sample.append(chunk)
        total += len(chunk)
        count += 1
    return sample


def _try_decode(sample: bytes, encoding: str) -> Optional[str]:
    data = sample
    if encoding.startswith("utf-16") and len(data) % 2:
        data = data[:-1]
    if not data:
        return ""
    try:
        return data.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        return None


def detect_encoding(
    chunks: Iterable[bytes],
    override: Optional[str] = None,
    *,
    label: str = "text",
    max_entries: int = SAMPLE_ENTRIES,
    max_bytes: int = SAMPLE_MAX_BYTES,
) -> str:
    """Detect the encoding of a sequence of byte chunks.

    ``chunks`` should be the individual headword or XML fragments. The sample
    is capped by count and size; detection is independent per region.
    """

    if override:
        return validate_codec(override)

    sample = _sample_chunks(chunks, max_entries, max_bytes)
    if not sample:
        return "utf-8"

    bom = _bom_encoding(sample[0])
    if bom is not None:
        return bom

    joined = b"".join(sample)
    for encoding in CANDIDATES:
        text = _try_decode(joined, encoding)
        if text is None:
            continue
        if is_plausible_text(text):
            return encoding

    raise EncodingError(
        "could not determine the {} encoding".format(label),
        hint="Pass --word-encoding/--definition-encoding explicitly.",
    )


def decode_strict(
    data: bytes, encoding: str, *, label: str, index: Optional[int] = None
) -> str:
    """Decode bytes, converting a decode failure into a user-facing error."""

    try:
        text = data.decode(encoding)
    except UnicodeDecodeError as exc:
        location = "entry {}".format(index) if index is not None else label
        raise EncodingError(
            "{} is not valid {} (byte offset {})".format(location, encoding, exc.start)
        )
    if text.startswith("\ufeff"):
        text = text[1:]
    return text
