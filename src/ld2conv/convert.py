"""Turn raw LD2 records into logical dictionary entries."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from .encodings import decode_strict, detect_encoding
from .ld2 import Ld2File, RawEntry
from .markup import html_from_markup, text_from_markup
from .stardict import Entry

MAX_DEFINITION_BYTES = 1024 * 1024

WarningFn = Callable[[str, str], None]

_SPACE_RUN_RE = re.compile(r" +")
_CONTROL_SPACE_RE = re.compile(r"[\r\n\t]+")


@dataclass
class ConversionResult:
    entries: List[Entry]
    word_encoding: str
    definition_encoding: str
    source_entries: int
    skipped_empty_words: int
    empty_definitions: int
    truncated_words: int
    truncated_definitions: int


def _truncate_utf8(text: str, max_bytes: int) -> "tuple[str, bool]":
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text, False
    if max_bytes <= 0:
        return "", True
    return encoded[:max_bytes].decode("utf-8", "ignore"), True


def clean_headword(text: str) -> str:
    """Normalize a decoded headword without changing its meaning."""

    text = text.replace("\x00", "")
    text = _CONTROL_SPACE_RE.sub(" ", text)
    text = _SPACE_RUN_RE.sub(" ", text)
    return text.strip()


def split_alternates(text: str) -> "tuple[str, List[str]]":
    """Split ``main|alt1|alt2`` into a main headword and synonyms."""

    parts = [part.strip() for part in text.split("|")]
    parts = [part for part in parts if part]
    if not parts:
        return "", []
    main = parts[0]
    synonyms: List[str] = []
    for part in parts[1:]:
        if part != main and part not in synonyms:
            synonyms.append(part)
    return main, synonyms


def _normalizer(mode: str):
    if mode == "none":
        return lambda text: text
    return lambda text: unicodedata.normalize(mode, text)


def build_entries(
    reader: Ld2File,
    *,
    format: str = "text",
    word_encoding: Optional[str] = None,
    definition_encoding: Optional[str] = None,
    normalize: str = "none",
    max_word_bytes: int = 255,
    max_definition_bytes: int = MAX_DEFINITION_BYTES,
    warn: Optional[WarningFn] = None,
) -> ConversionResult:
    """Convert every raw entry, resolving references and applying markup rules."""

    def report(kind: str, message: str) -> None:
        if warn is not None:
            warn(kind, message)

    raw_entries = list(reader.iter_raw_entries(report))
    by_index: Dict[int, RawEntry] = {entry.index: entry for entry in raw_entries}
    total = reader.info.entry_count

    words_encoding = detect_encoding(
        (entry.word_bytes for entry in raw_entries),
        word_encoding,
        label="headword",
    )
    definitions_encoding = detect_encoding(
        (entry.xml_bytes for entry in raw_entries),
        definition_encoding,
        label="definition",
    )
    normalize_text = _normalizer(normalize)
    convert_markup = html_from_markup if format == "html" else text_from_markup

    converted_cache: Dict[int, str] = {}

    def convert_fragment(raw_xml: bytes, index: int) -> str:
        if index in converted_cache:
            return converted_cache[index]
        text = decode_strict(
            raw_xml, definitions_encoding, label="definition", index=index
        )
        result = convert_markup(normalize_text(text))
        converted_cache[index] = result
        return result

    entries: List[Entry] = []
    skipped_empty_words = 0
    empty_definitions = 0
    truncated_words = 0
    truncated_definitions = 0

    for raw in raw_entries:
        headword_text = decode_strict(
            raw.word_bytes, words_encoding, label="headword", index=raw.index
        )
        cleaned = clean_headword(normalize_text(headword_text))
        main, synonyms = split_alternates(cleaned)
        if not main:
            skipped_empty_words += 1
            report(
                "empty-word",
                "entry {} has an empty headword; skipped".format(raw.index),
            )
            continue

        main, truncated = _truncate_utf8(main, max_word_bytes)
        if truncated:
            truncated_words += 1
            report(
                "word-size",
                "entry {} headword exceeds {} bytes; truncated".format(
                    raw.index, max_word_bytes
                ),
            )
        if not main:
            skipped_empty_words += 1
            report(
                "empty-word",
                "entry {} becomes empty after truncation; skipped".format(raw.index),
            )
            continue

        safe_synonyms: List[str] = []
        for synonym in synonyms:
            value, was_truncated = _truncate_utf8(synonym, max_word_bytes)
            if was_truncated:
                truncated_words += 1
                report(
                    "word-size",
                    "entry {} synonym exceeds {} bytes; truncated".format(
                        raw.index, max_word_bytes
                    ),
                )
            if value and value != main and value not in safe_synonyms:
                safe_synonyms.append(value)

        parts: List[str] = []
        own = convert_fragment(raw.xml_bytes, raw.index)
        if own:
            parts.append(own)

        for reference in raw.ref_indexes:
            if reference == raw.index:
                report(
                    "reference",
                    "entry {} references itself; ignored".format(raw.index),
                )
                continue
            if reference >= total:
                report(
                    "reference",
                    "entry {} references missing entry {}; ignored".format(
                        raw.index, reference
                    ),
                )
                continue
            target = by_index.get(reference)
            if target is None:
                report(
                    "reference",
                    "entry {} references skipped entry {}; ignored".format(
                        raw.index, reference
                    ),
                )
                continue
            part = convert_fragment(target.xml_bytes, reference)
            if part and part not in parts:
                parts.append(part)

        definition = "\n".join(parts)
        if not definition:
            empty_definitions += 1
            report(
                "empty-definition",
                "entry {} ({!r}) has an empty definition".format(
                    raw.index, main
                ),
            )

        if len(definition.encode("utf-8")) > max_definition_bytes:
            definition, _ = _truncate_utf8(definition, max_definition_bytes)
            truncated_definitions += 1
            report(
                "definition-size",
                "entry {} ({!r}) definition exceeds {} bytes; truncated".format(
                    raw.index, main, max_definition_bytes
                ),
            )

        entries.append(
            Entry(
                headword=main,
                definition=definition,
                synonyms=safe_synonyms,
                source_index=raw.index,
            )
        )

    return ConversionResult(
        entries=entries,
        word_encoding=words_encoding,
        definition_encoding=definitions_encoding,
        source_entries=len(raw_entries),
        skipped_empty_words=skipped_empty_words,
        empty_definitions=empty_definitions,
        truncated_words=truncated_words,
        truncated_definitions=truncated_definitions,
    )
