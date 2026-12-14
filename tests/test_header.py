from __future__ import annotations

import struct
from pathlib import Path

import pytest

from ld2_builder import build_ld2, patch_bytes, patch_u32
from ld2conv.errors import Ld2FormatError, UnsupportedLd2Error
from ld2conv.ld2 import HEADER_SIZE, Ld2File, read_info


def test_sample_header(sample_path: Path) -> None:
    info = read_info(sample_path)
    assert info.version == (2, 5)
    assert info.version_string == "2.5"
    assert info.dict_id == "7f5f6a3e6ede684a9e7935fb04825b4c"
    assert info.dict_type == 3
    assert info.offset_data == 0x15E0
    assert info.entry_count == 52196
    assert info.record_count == 52197
    assert info.stream_count == 369
    assert info.index_len == 521970
    assert info.words_len == 454353
    assert info.xml_len == 5069016
    assert info.total_inflated == 6045339
    assert info.offset_index == 0x15FC
    assert info.comp_header == 0x3458C


def test_synthetic_header(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "mini.ld2", small_entries, prelude_size=0x40)
    info = read_info(path)
    assert info.version == (2, 5)
    assert info.dict_type == 3
    assert info.entry_count == 3
    assert info.offset_data == HEADER_SIZE + 0x40
    assert info.total_inflated == info.index_len + info.words_len + info.xml_len


def test_wrong_magic(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries)
    patch_bytes(path, 0, b"NOPE")
    with pytest.raises(Ld2FormatError, match="not a Lingoes LD2"):
        read_info(path)


def test_ldx_rejected(tmp_path: Path) -> None:
    path = tmp_path / "sound.ldx"
    path.write_bytes(b"?LDX" + b"\x00" * 200)
    with pytest.raises(UnsupportedLd2Error, match="LDX"):
        read_info(path)


def test_short_file(tmp_path: Path) -> None:
    path = tmp_path / "short.ld2"
    path.write_bytes(b"?LD2")
    with pytest.raises(Ld2FormatError, match="too small"):
        read_info(path)


def test_summary_offset_out_of_range(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries)
    patch_u32(path, 0x5C, 0x7FFFFFFF)
    with pytest.raises(Ld2FormatError, match="summary offset"):
        read_info(path)


def test_index_length_must_be_multiple_of_ten(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries)
    data = path.read_bytes()
    offset_data = struct.unpack_from("<I", data, 0x5C)[0] + 0x60
    patch_u32(path, offset_data + 12, 11)
    with pytest.raises(Ld2FormatError, match="multiple of 10"):
        read_info(path)


def test_alternate_dictionary_header(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "alt.ld2", small_entries, dict_type=7)
    info = read_info(path)
    assert info.dict_type == 7
    assert info.entry_count == 3


def test_alternate_header_missing(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries, dict_type=7)
    data = bytearray(path.read_bytes())
    # Force the alternate header past the end of the file.
    offset_data = struct.unpack_from("<I", data, 0x5C)[0] + 0x60
    struct.pack_into("<I", data, offset_data + 4, 0x7FFFFFFF)
    path.write_bytes(bytes(data))
    with pytest.raises(UnsupportedLd2Error, match="not supported"):
        read_info(path)


def test_empty_dictionary_rejected(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "empty.ld2", small_entries)
    data = path.read_bytes()
    offset_data = struct.unpack_from("<I", data, 0x5C)[0] + 0x60
    patch_u32(path, offset_data + 16, 0)
    with pytest.raises(UnsupportedLd2Error, match="readable dictionary"):
        read_info(path)


def test_flags_counts(sample_path: Path) -> None:
    reader = Ld2File(sample_path)
    flags = reader.info.flags_counts
    assert flags[0] == 51917
    assert flags[1] == 279
    assert flags[0] + flags[1] == reader.info.entry_count
