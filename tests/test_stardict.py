from __future__ import annotations

from pathlib import Path

import pytest

import ld2conv.stardict as stardict_module
from ld2conv.errors import OutputError
from ld2conv.stardict import (
    Entry,
    read_ifo,
    read_stardict,
    stardict_key,
    validate_stardict,
    write_stardict,
)


def _write(entries, output: Path, **overrides):
    options = dict(
        basename="test",
        bookname="Test Dictionary",
        description="converted for tests",
        date="2026.12.14",
    )
    options.update(overrides)
    return write_stardict(entries, output, **options)


def test_stardict_key_matches_ascii_casefold() -> None:
    assert stardict_key("Apple") < stardict_key("apple")
    assert stardict_key("apple") < stardict_key("banana")
    assert stardict_key("Banana") < stardict_key("banana")
    assert stardict_key("A") < stardict_key("a")


def test_write_and_read_back(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    result = _write(
        [
            Entry("beta", "second"),
            Entry("Alpha", "first"),
            Entry("alpha", "first again"),
        ],
        output,
    )
    assert result.wordcount == 3
    assert result.synwordcount == 0
    assert result.syn_path is None

    data = read_stardict(output)
    assert [record[0] for record in data.records] == ["Alpha", "alpha", "beta"]
    assert data.dict_data == b"firstfirst againsecond"
    assert data.ifo["bookname"] == "Test Dictionary"
    assert data.ifo["date"] == "2026.12.14"
    assert data.ifo["sametypesequence"] == "m"
    assert int(data.ifo["wordcount"]) == 3
    assert int(data.ifo["idxfilesize"]) == result.idx_size
    validate_stardict(output)


def test_duplicate_headwords_merge(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    result = _write(
        [
            Entry("alpha", "one"),
            Entry("alpha", "two"),
            Entry("alpha", "two"),
        ],
        output,
    )
    assert result.wordcount == 1
    assert result.duplicates_merged == 2
    data = read_stardict(output)
    assert data.records == [("alpha", 0, len(b"one\ntwo"))]
    assert data.dict_data == b"one\ntwo"


def test_duplicates_can_be_kept(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    result = _write(
        [Entry("alpha", "one"), Entry("alpha", "two")],
        output,
        merge_duplicates=False,
    )
    assert result.wordcount == 2
    data = read_stardict(output)
    assert [record[0] for record in data.records] == ["alpha", "alpha"]
    assert data.dict_data == b"onetwo"


def test_synonyms_are_sorted_and_counted(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    result = _write(
        [
            Entry("main", "definition", ["zeta", "alpha", "main"]),
            Entry("other", "other definition", ["alpha"]),
        ],
        output,
    )
    assert result.synwordcount == 3
    assert result.syn_path is not None
    data = read_stardict(output)
    assert data.synonyms == [("alpha", 0), ("alpha", 1), ("zeta", 0)]
    assert data.ifo["synwordcount"] == "3"
    validate_stardict(output)


def test_synonyms_can_be_disabled(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    result = _write(
        [Entry("main", "definition", ["alt"])], output, synonyms=False
    )
    assert result.synwordcount == 0
    assert not (output / "test.syn").exists()
    assert "synwordcount" not in read_ifo(output / "test.ifo")


def test_html_mode(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    _write([Entry("alpha", "<b>bold</b>")], output, format="html")
    data = read_stardict(output)
    assert data.ifo["sametypesequence"] == "h"
    assert data.dict_data == b"<b>bold</b>"


def test_large_file_mode(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    result = _write([Entry("alpha", "one"), Entry("beta", "two")], output, large_file=True)
    data = read_stardict(output)
    assert data.ifo["version"] == "3.0.0"
    assert data.ifo["idxoffsetbits"] == "64"
    assert int(data.ifo["idxfilesize"]) == result.idx_size
    # 64-bit offsets use eight bytes per record.
    record_size = len("alpha".encode("utf-8")) + 1 + 8 + 4
    assert result.idx_size == record_size + len("beta".encode("utf-8")) + 1 + 8 + 4


def test_existing_output_requires_force(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    _write([Entry("alpha", "one")], output)
    with pytest.raises(OutputError, match="already exists"):
        _write([Entry("beta", "two")], output)
    result = _write([Entry("beta", "two")], output, force=True)
    assert result.wordcount == 1
    assert read_stardict(output).records[0][0] == "beta"


def test_force_keeps_old_output_on_failure(tmp_path: Path, monkeypatch) -> None:
    output = tmp_path / "dict.stardict"
    _write([Entry("alpha", "one")], output)
    old = (output / "test.dict").read_bytes()

    def boom(path):
        raise RuntimeError("validation exploded")

    monkeypatch.setattr(stardict_module, "read_stardict", boom)
    with pytest.raises(RuntimeError, match="validation exploded"):
        _write([Entry("beta", "two")], output, force=True)

    assert (output / "test.dict").read_bytes() == old
    leftovers = list(tmp_path.glob(".dict.stardict.tmp-*"))
    assert leftovers == []


def test_invalid_basename(tmp_path: Path) -> None:
    with pytest.raises(OutputError, match="basename"):
        _write([Entry("alpha", "one")], tmp_path / "dict.stardict", basename="a/b")


def test_overlong_headword_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(OutputError, match="under 256 bytes"):
        _write([Entry("x" * 300, "one")], tmp_path / "dict.stardict")


def test_no_entries_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(OutputError, match="no entries"):
        _write([], tmp_path / "dict.stardict")


def test_validator_detects_bad_utf8(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    _write([Entry("alpha", "one")], output)
    dict_path = output / "test.dict"
    dict_path.write_bytes(b"\xff\xfe")
    with pytest.raises(OutputError):
        validate_stardict(output)


def test_validator_detects_size_mismatch(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    _write([Entry("alpha", "one")], output)
    idx_path = output / "test.idx"
    idx_path.write_bytes(idx_path.read_bytes() + b"\x00")
    with pytest.raises(OutputError, match=".idx size"):
        validate_stardict(output)


def test_validator_detects_unsorted_idx(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    _write([Entry("alpha", "one"), Entry("beta", "two")], output)
    idx_path = output / "test.idx"
    data = idx_path.read_bytes()
    nul1 = data.index(b"\x00")
    rec1_end = nul1 + 1 + 8
    nul2 = data.index(b"\x00", rec1_end)
    rec2_end = nul2 + 1 + 8
    idx_path.write_bytes(data[rec1_end:rec2_end] + data[:rec1_end])
    with pytest.raises(OutputError, match="not sorted|contiguous"):
        validate_stardict(output)


def test_output_layout(tmp_path: Path) -> None:
    output = tmp_path / "dict.stardict"
    result = _write([Entry("alpha", "one")], output)
    assert result.ifo_path.name == "test.ifo"
    assert result.idx_path.name == "test.idx"
    assert result.dict_path.name == "test.dict"
    assert {path.name for path in output.iterdir()} == {
        "test.ifo",
        "test.idx",
        "test.dict",
    }
