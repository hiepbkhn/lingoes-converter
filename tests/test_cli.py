from __future__ import annotations

import json
from pathlib import Path

import pytest

from ld2_builder import build_ld2
from ld2conv.cli import main, parse_size, sanitize_basename
from ld2conv.stardict import read_ifo, read_stardict


@pytest.fixture
def input_file(tmp_path: Path, small_entries) -> Path:
    return build_ld2(tmp_path / "mini.ld2", small_entries)


def test_default_conversion(tmp_path: Path, input_file: Path, capsys) -> None:
    code = main([str(input_file)])
    captured = capsys.readouterr()
    assert code == 0
    output = tmp_path / "mini.stardict"
    assert output.is_dir()
    assert (output / "mini.ifo").exists()
    assert (output / "mini.idx").exists()
    assert (output / "mini.dict").exists()
    assert "Entries:    3" in captured.out
    assert "words=UTF-8, definitions=UTF-8" in captured.out


def test_explicit_output_and_basename(tmp_path: Path, input_file: Path) -> None:
    output = tmp_path / "out"
    code = main(
        [
            str(input_file),
            "-o",
            str(output),
            "--basename",
            "custom",
            "--bookname",
            "My Book",
            "--date",
            "2025.01.02",
        ]
    )
    assert code == 0
    ifo = read_ifo(output / "custom.ifo")
    assert ifo["bookname"] == "My Book"
    assert ifo["date"] == "2025.01.02"


def test_check_only_writes_nothing(tmp_path: Path, input_file: Path, capsys) -> None:
    code = main([str(input_file), "--check-only"])
    captured = capsys.readouterr()
    assert code == 0
    assert not (tmp_path / "mini.stardict").exists()
    assert "check only" in captured.out
    assert "Entries:    3" in captured.out


def test_json_summary(tmp_path: Path, input_file: Path, capsys) -> None:
    code = main([str(input_file), "--json", "--date", "2026.12.14"])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["counts"]["entries"] == 3
    assert payload["encodings"]["words"] == "UTF-8"
    assert payload["files"]["idx"] > 0
    assert payload["ld2"]["entries"] == 3
    assert payload["check_only"] is False


def test_json_check_only(tmp_path: Path, input_file: Path, capsys) -> None:
    code = main([str(input_file), "--check-only", "--json"])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["check_only"] is True
    assert payload["files"] == {"ifo": 0, "idx": 0, "dict": 0, "syn": 0}
    assert not (tmp_path / "mini.stardict").exists()


def test_missing_input(tmp_path: Path, capsys) -> None:
    code = main([str(tmp_path / "missing.ld2")])
    captured = capsys.readouterr()
    assert code == 2
    assert "input file not found" in captured.err
    assert "Traceback" not in captured.err


def test_ldx_rejected(tmp_path: Path, capsys) -> None:
    path = tmp_path / "sound.ldx"
    path.write_bytes(b"?LDX" + b"\x00" * 100)
    code = main([str(path)])
    captured = capsys.readouterr()
    assert code == 2
    assert "LDX" in captured.err


def test_unknown_encoding_override(tmp_path: Path, input_file: Path, capsys) -> None:
    code = main([str(input_file), "--word-encoding", "not-a-codec"])
    captured = capsys.readouterr()
    assert code == 3
    assert "unknown encoding" in captured.err


def test_output_exists_needs_force(tmp_path: Path, input_file: Path, capsys) -> None:
    assert main([str(input_file)]) == 0
    capsys.readouterr()
    code = main([str(input_file)])
    captured = capsys.readouterr()
    assert code == 4
    assert "already exists" in captured.err
    assert main([str(input_file), "--force"]) == 0


def test_source_date_epoch(
    tmp_path: Path, input_file: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1734134400")
    assert main([str(input_file)]) == 0
    ifo = read_ifo(tmp_path / "mini.stardict" / "mini.ifo")
    assert ifo["date"] == "2024.12.14"


def test_synonyms_from_alternate_words(tmp_path: Path) -> None:
    path = build_ld2(
        tmp_path / "alt.ld2",
        [("main|alt", "<C><N>definition</N></C>"), ("other", "<C><N>x</N></C>")],
    )
    assert main([str(path)]) == 0
    data = read_stardict(tmp_path / "alt.stardict")
    assert data.synonyms == [("alt", 0)]
    assert data.ifo["synwordcount"] == "1"


def test_no_synonyms(tmp_path: Path) -> None:
    path = build_ld2(
        tmp_path / "alt.ld2",
        [("main|alt", "<C><N>definition</N></C>")],
    )
    assert main([str(path), "--no-synonyms"]) == 0
    output = tmp_path / "alt.stardict"
    assert not (output / "alt.syn").exists()
    assert "synwordcount" not in read_ifo(output / "alt.ifo")


def test_html_format(tmp_path: Path, input_file: Path) -> None:
    assert main([str(input_file), "--format", "html"]) == 0
    ifo = read_ifo(tmp_path / "mini.stardict" / "mini.ifo")
    assert ifo["sametypesequence"] == "h"


def test_invalid_max_word_bytes(tmp_path: Path, input_file: Path, capsys) -> None:
    code = main([str(input_file), "--max-word-bytes", "0"])
    captured = capsys.readouterr()
    assert code == 4
    assert "--max-word-bytes" in captured.err


def test_max_inflated_size(tmp_path: Path, input_file: Path, capsys) -> None:
    code = main([str(input_file), "--max-inflated-size", "16"])
    captured = capsys.readouterr()
    assert code == 2
    assert "above the limit" in captured.err


def test_quiet(tmp_path: Path, input_file: Path, capsys) -> None:
    assert main([str(input_file), "-q"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_parse_size() -> None:
    assert parse_size("1") == 1
    assert parse_size("2K") == 2048
    assert parse_size("3M") == 3 * 1024 ** 2
    assert parse_size("2G") == 2 * 1024 ** 3


def test_sanitize_basename() -> None:
    assert sanitize_basename("a/b\\c") == "a_b_c"
    assert sanitize_basename("...") == "dictionary"
    assert sanitize_basename("  name  ") == "name"


def test_version(capsys) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert "ld2conv" in capsys.readouterr().out
