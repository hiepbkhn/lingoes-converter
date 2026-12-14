from __future__ import annotations

import struct
from pathlib import Path

import pytest

from ld2_builder import build_ld2, find_comp_header, find_data_start, patch_bytes, patch_u32
from ld2conv.errors import Ld2FormatError, UnsupportedLd2Error
from ld2conv.ld2 import Ld2File, read_info


def test_single_stream(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "one.ld2", small_entries, streams=1)
    info = read_info(path)
    assert info.stream_count == 1
    reader = Ld2File(path)
    assert len(reader.inflated) == info.total_inflated


def test_multiple_streams(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "many.ld2", small_entries, streams=5)
    info = read_info(path)
    assert info.stream_count > 1
    reader = Ld2File(path)
    assert len(reader.inflated) == info.total_inflated
    assert [entry.word_bytes for entry in reader.iter_raw_entries()] == [
        b"alpha",
        b"beta",
        b"gamma",
    ]


def test_non_monotonic_boundary(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries, streams=4)
    data = path.read_bytes()
    comp_header = find_comp_header(data)
    patch_u32(path, comp_header + 16, 0)
    with pytest.raises(Ld2FormatError, match="not increasing"):
        read_info(path)


def test_truncated_zlib_stream(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries, streams=1)
    data = path.read_bytes()
    start = find_data_start(data)
    patch_bytes(path, start + 2, b"\x00")
    with pytest.raises(Ld2FormatError):
        Ld2File(path)


def test_inflated_size_mismatch(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries)
    data = path.read_bytes()
    comp_header = find_comp_header(data)
    total = struct.unpack_from("<I", data, comp_header)[0]
    patch_u32(path, comp_header, total + 1)
    with pytest.raises(Ld2FormatError, match="inflated size"):
        read_info(path)


def test_stream_table_end_mismatch(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries, streams=1)
    data = path.read_bytes()
    comp_header = find_comp_header(data)
    last = struct.unpack_from("<I", data, comp_header + 12)[0]
    patch_u32(path, comp_header + 12, last - 1)
    with pytest.raises(Ld2FormatError):
        read_info(path)


def test_max_inflated_size(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "big.ld2", small_entries)
    with pytest.raises(UnsupportedLd2Error, match="above the limit"):
        read_info(path, max_inflated_size=16)


def test_declared_total_too_small(tmp_path: Path, small_entries) -> None:
    path = build_ld2(tmp_path / "bad.ld2", small_entries)
    data = path.read_bytes()
    comp_header = find_comp_header(data)
    offset_data = struct.unpack_from("<I", data, 0x5C)[0] + 0x60
    total = struct.unpack_from("<I", data, comp_header)[0]
    shorter = total - 1
    patch_u32(path, comp_header, shorter)
    # Keep the section sum consistent so parsing reaches decompression.
    xml_len = struct.unpack_from("<I", data, offset_data + 20)[0]
    patch_u32(path, offset_data + 20, xml_len - (total - shorter))
    with pytest.raises(Ld2FormatError, match="exceeds the declared|inflated"):
        Ld2File(path)


def test_sample_stream_count(sample_path: Path) -> None:
    info = read_info(sample_path)
    assert info.stream_count == 369
    assert info.data_start == 0x34B5C
    assert info.limit == 0x1DFE1F
