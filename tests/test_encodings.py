from __future__ import annotations

from pathlib import Path

import pytest

from ld2conv.encodings import (
    decode_strict,
    detect_encoding,
    display_name,
    is_plausible_text,
    validate_codec,
)
from ld2conv.errors import EncodingError


def test_detects_utf8_japanese() -> None:
    chunks = ["辞書".encode("utf-8"), "日本語".encode("utf-8")]
    assert detect_encoding(chunks) == "utf-8"


def test_detects_utf16le() -> None:
    chunks = ["מילון".encode("utf-16-le"), "עברית".encode("utf-16-le")]
    assert detect_encoding(chunks) == "utf-16-le"


def test_detects_euc_jp() -> None:
    chunks = ["辞書".encode("euc-jp"), "日本語".encode("euc-jp")]
    assert detect_encoding(chunks) == "euc-jp"


def test_ascii_is_utf8() -> None:
    assert detect_encoding([b"alpha", b"beta"]) == "utf-8"


def test_bom_is_honoured() -> None:
    assert detect_encoding([b"\xef\xbb\xbfhello"]) == "utf-8"
    assert detect_encoding([b"\xff\xfeh\x00i\x00"]) == "utf-16-le"


def test_invalid_bytes_raise() -> None:
    with pytest.raises(EncodingError, match="encoding"):
        detect_encoding([b"\xff\xff\xff\xff"])


def test_override_skips_detection() -> None:
    assert detect_encoding([b"hello"], override="ascii") == "ascii"
    assert detect_encoding([b"\xff\xfeh\x00i\x00"], override="utf-16-le") == "utf-16-le"


def test_unknown_override_raises() -> None:
    with pytest.raises(EncodingError, match="unknown encoding"):
        validate_codec("definitely-not-a-codec")


def test_decode_strict_reports_entry() -> None:
    with pytest.raises(EncodingError, match="entry 7"):
        decode_strict(b"\xff", "utf-8", label="headword", index=7)


def test_plausibility() -> None:
    assert is_plausible_text("hello")
    assert is_plausible_text("日本語")
    assert not is_plausible_text("bad\x00text")
    assert not is_plausible_text("bad\ufffdtext")
    assert not is_plausible_text("\ud800")


def test_display_names() -> None:
    assert display_name("utf-8") == "UTF-8"
    assert display_name("utf-16-le") == "UTF-16LE"
    assert display_name("euc-jp") == "EUC-JP"


def test_hebrew_sample_encodings(hebrew_path: Path) -> None:
    from ld2conv.ld2 import Ld2File

    reader = Ld2File(hebrew_path)
    entries = list(reader.iter_raw_entries())
    assert detect_encoding(entry.word_bytes for entry in entries) == "utf-16-le"
    assert detect_encoding(entry.xml_bytes for entry in entries) == "utf-8"
