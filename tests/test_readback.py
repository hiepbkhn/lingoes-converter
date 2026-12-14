from __future__ import annotations

from pathlib import Path

from ld2conv.stardict import Entry, read_stardict, stardict_key, validate_stardict, write_stardict


def _write(entries, output: Path):
    return write_stardict(
        entries,
        output,
        basename="readback",
        bookname="Readback",
        description="readback test",
        date="2026.12.14",
    )


def test_every_record_resolves(tmp_path: Path) -> None:
    entries = [
        Entry("alpha", "plain"),
        Entry("beta", "multi\nline"),
        Entry("gamma", ""),
        Entry("デルタ", "日本語の定義"),
        Entry("epsilon", "with <tag> and & entity"),
    ]
    output = tmp_path / "readback.stardict"
    result = _write(entries, output)
    data = read_stardict(output)

    assert len(data.records) == len(entries)
    assert int(data.ifo["wordcount"]) == len(entries) == result.wordcount
    assert int(data.ifo["idxfilesize"]) == result.idx_size

    for word, offset, size in data.records:
        definition = data.dict_data[offset : offset + size]
        if word == "gamma":
            assert definition == b""
        else:
            assert definition.decode("utf-8")

    keys = [stardict_key(word) for word, _offset, _size in data.records]
    assert keys == sorted(keys)
    validate_stardict(output)


def test_empty_definition_round_trips(tmp_path: Path) -> None:
    output = tmp_path / "readback.stardict"
    _write([Entry("empty", "")], output)
    data = read_stardict(output)
    assert data.records == [("empty", 0, 0)]
    assert data.dict_data == b""


def test_definitions_are_contiguous(tmp_path: Path) -> None:
    output = tmp_path / "readback.stardict"
    _write([Entry("a", "1"), Entry("b", "22"), Entry("c", "333")], output)
    data = read_stardict(output)
    expected = 0
    for _word, offset, size in data.records:
        assert offset == expected
        expected += size
    assert expected == len(data.dict_data)
