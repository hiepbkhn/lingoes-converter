from __future__ import annotations

from pathlib import Path

import pytest

from ld2_builder import build_ld2
from ld2conv.convert import build_entries
from ld2conv.errors import Ld2FormatError
from ld2conv.ld2 import Ld2File


def test_entries_are_in_source_order(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "mini.ld2", small_entries)
    reader = Ld2File(path)
    entries = list(reader.iter_raw_entries())
    assert [entry.index for entry in entries] == [0, 1, 2]
    assert [entry.word_bytes for entry in entries] == [b"alpha", b"beta", b"gamma"]
    assert [entry.xml_bytes[:4] for entry in entries] == [b"<C><", b"<C><", b"<C><"]


def test_reference_lists_and_flags(tmp_path: Path) -> None:
    entries = [
        ("alpha", "<C>first</C>"),
        ("beta", "<C>second</C>"),
    ]
    path = build_ld2(
        tmp_path / "refs.ld2",
        entries,
        refs=[[1], []],
        flags=[1, 0],
    )
    reader = Ld2File(path)
    raw = list(reader.iter_raw_entries())
    assert raw[0].ref_indexes == (1,)
    assert raw[0].word_bytes == b"alpha"
    assert raw[0].flags == 1
    assert raw[1].ref_indexes == ()
    assert raw[1].flags == 0
    assert reader.info.flags_counts == {0: 1, 1: 1}


def test_build_entries_appends_references(tmp_path: Path) -> None:
    entries = [
        ("alpha", "<C><F><N>first</N></F></C>"),
        ("beta", "<C><F><N>second</N></F></C>"),
    ]
    path = build_ld2(tmp_path / "refs.ld2", entries, refs=[[1], []])
    reader = Ld2File(path)
    result = build_entries(reader)
    by_word = {entry.headword: entry.definition for entry in result.entries}
    assert by_word["alpha"] == "first\nsecond"
    assert by_word["beta"] == "second"
    assert result.source_entries == 2


def test_self_reference_is_ignored(tmp_path: Path) -> None:
    entries = [("alpha", "<C>first</C>"), ("beta", "<C>second</C>")]
    path = build_ld2(tmp_path / "refs.ld2", entries, refs=[[0], []])
    reader = Ld2File(path)
    warnings = []
    result = build_entries(reader, warn=lambda kind, message: warnings.append((kind, message)))
    by_word = {entry.headword: entry.definition for entry in result.entries}
    assert by_word["alpha"] == "first"
    assert warnings[0][0] == "reference"
    assert "itself" in warnings[0][1]


def test_missing_reference_is_ignored(tmp_path: Path) -> None:
    entries = [("alpha", "<C>first</C>"), ("beta", "<C>second</C>")]
    path = build_ld2(tmp_path / "refs.ld2", entries, refs=[[99], []])
    reader = Ld2File(path)
    warnings = []
    result = build_entries(reader, warn=lambda kind, message: warnings.append((kind, message)))
    by_word = {entry.headword: entry.definition for entry in result.entries}
    assert by_word["alpha"] == "first"
    assert any("missing entry 99" in message for _kind, message in warnings)


def test_sentinel_is_validated(tmp_path: Path) -> None:
    entries = [("alpha", "<C>first</C>")]
    path = build_ld2(tmp_path / "bad.ld2", entries, sentinel=(5, 5))
    with pytest.raises(Ld2FormatError, match="sentinel"):
        Ld2File(path)


def test_empty_definition_is_kept(tmp_path: Path) -> None:
    entries = [("alpha", "<C><F><H /></F></C>"), ("beta", "<C>second</C>")]
    path = build_ld2(tmp_path / "empty.ld2", entries)
    reader = Ld2File(path)
    warnings = []
    result = build_entries(reader, warn=lambda kind, message: warnings.append((kind, message)))
    by_word = {entry.headword: entry.definition for entry in result.entries}
    assert by_word["alpha"] == ""
    assert result.empty_definitions == 1
    assert any(kind == "empty-definition" for kind, _ in warnings)


def test_empty_headword_is_skipped(tmp_path: Path) -> None:
    entries = [("   ", "<C>nothing</C>"), ("beta", "<C>second</C>")]
    path = build_ld2(tmp_path / "empty-word.ld2", entries)
    reader = Ld2File(path)
    result = build_entries(reader)
    assert [entry.headword for entry in result.entries] == ["beta"]
    assert result.skipped_empty_words == 1
