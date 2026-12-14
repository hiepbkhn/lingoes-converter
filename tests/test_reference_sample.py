from __future__ import annotations

import time
from pathlib import Path

import pytest

from ld2conv.cli import main
from ld2conv.convert import build_entries
from ld2conv.ld2 import Ld2File
from ld2conv.stardict import read_stardict

pytestmark = pytest.mark.reference


def _definitions(directory: Path) -> dict:
    data = read_stardict(directory)
    return {
        word: data.dict_data[offset : offset + size].decode("utf-8")
        for word, offset, size in data.records
    }


def test_japanese_acceptance(sample_path: Path, tmp_path: Path) -> None:
    output = tmp_path / "japanese.stardict"
    started = time.monotonic()
    code = main(
        [
            str(sample_path),
            "-o",
            str(output),
            "--date",
            "2026.12.14",
        ]
    )
    elapsed = time.monotonic() - started
    assert code == 0
    assert elapsed < 10

    data = read_stardict(output)
    assert data.ifo["wordcount"] == "52196"
    assert int(data.ifo["idxfilesize"]) == 924117
    assert len(data.dict_data) == 3046270
    assert data.ifo["sametypesequence"] == "m"
    assert data.synonyms == []
    assert not (output / "japanese.syn").exists()

    definitions = _definitions(output)
    assert definitions["a-ban"] == "アーバン, urban"
    assert definitions["a-bandezain"] == "アーバンデザイン, urban design"
    assert definitions["chousho"] == (
        "調書 [ちょうしょ], protocol, preliminary memo\n"
        ":01 長所 [ちょうしょ], strong point"
    )
    assert definitions["zutto"] == "ずっと, consecutively, throughout, a lot"
    assert definitions["zuuzuushii"] == (
        "図々しい [ずうずうしい], impudent, shameless\n"
        ":01 図図しい [ずうずうしい], impudent, shameless"
    )
    assert definitions["hougakukeidaigakuinkyoutsuunyuugakushiken"]
    assert data.records[0][0] == "a-ban"
    assert data.records[-1][0] == "zuuzuushii"
    assert max(len(word.encode("utf-8")) for word, _offset, _size in data.records) == 41
    assert sum(1 for _word, _offset, size in data.records if size == 0) == 0


def test_japanese_parse_statistics(sample_path: Path) -> None:
    reader = Ld2File(sample_path)
    assert reader.info.version_string == "2.5"
    assert reader.info.dict_id == "7f5f6a3e6ede684a9e7935fb04825b4c"
    assert reader.info.entry_count == 52196
    assert reader.info.stream_count == 369
    assert reader.info.total_inflated == 6045339
    assert reader.info.flags_counts == {0: 51917, 1: 279}

    result = build_entries(reader, max_word_bytes=255)
    assert result.word_encoding == "utf-8"
    assert result.definition_encoding == "utf-8"
    assert len(result.entries) == 52196
    assert result.empty_definitions == 0
    assert result.skipped_empty_words == 0


def test_japanese_reproducible(sample_path: Path, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1734134400")
    first = tmp_path / "first.stardict"
    second = tmp_path / "second.stardict"
    assert main([str(sample_path), "-o", str(first)]) == 0
    assert main([str(sample_path), "-o", str(second)]) == 0

    # The basename comes from the input stem for both runs.
    first_files = sorted(path.name for path in first.iterdir())
    second_files = sorted(path.name for path in second.iterdir())
    assert first_files == second_files
    for name in first_files:
        assert (first / name).read_bytes() == (second / name).read_bytes()
    ifo = (first / first_files[0]).read_text(encoding="utf-8")
    if "date=" in ifo:
        assert "date=2024.12.14" in ifo


def test_hebrew_acceptance(hebrew_path: Path, tmp_path: Path) -> None:
    output = tmp_path / "hebrew.stardict"
    code = main([str(hebrew_path), "-o", str(output), "--date", "2026.12.14"])
    assert code == 0

    data = read_stardict(output)
    assert data.ifo["wordcount"] == "87588"
    assert int(data.ifo["idxfilesize"]) == 2307549
    assert len(data.dict_data) == 3320114
    assert data.synonyms == []

    definitions = _definitions(output)
    collapsed = "אינו יכול לפגוע אפילו בזבוב"
    assert collapsed in definitions
    assert definitions[collapsed]
    assert "ג'ון ויליאם סטרט ריילי" in definitions

    reader = Ld2File(hebrew_path)
    result = build_entries(reader)
    assert result.word_encoding == "utf-16-le"
    assert result.definition_encoding == "utf-8"
    assert len(result.entries) == 87588
    assert result.empty_definitions == 0
