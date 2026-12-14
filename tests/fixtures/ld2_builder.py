"""Build small but structurally valid Lingoes LD2 files for tests."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import List, Optional, Sequence, Tuple, Union

DEFAULT_DICT_ID = bytes.fromhex("00112233445566778899aabbccddeeff")
TRAILING_BYTE = b"\x00"


def _as_bytes(value: Union[str, bytes], encoding: str) -> bytes:
    if isinstance(value, bytes):
        return value
    return value.encode(encoding)


def _build_inflated(
    entries: Sequence[Tuple[Union[str, bytes], Union[str, bytes]]],
    word_encoding: str,
    xml_encoding: str,
    flags: Optional[Sequence[int]],
    refs: Optional[Sequence[Sequence[int]]],
    sentinel: Optional[Tuple[int, int]],
) -> Tuple[bytes, int, int, int]:
    records = bytearray()
    words = bytearray()
    xml = bytearray()

    for index, (word, definition) in enumerate(entries):
        word_bytes = _as_bytes(word, word_encoding)
        xml_bytes = _as_bytes(definition, xml_encoding)
        entry_refs = list(refs[index]) if refs is not None else []
        word_start = len(words)
        xml_start = len(xml)
        for reference in entry_refs:
            words += struct.pack("<I", reference)
        words += word_bytes
        xml += xml_bytes
        flag = flags[index] if flags is not None else 0
        records += struct.pack("<IIBB", word_start, xml_start, flag, len(entry_refs))

    if sentinel is None:
        sentinel = (len(words), len(xml))
    records += struct.pack("<IIBB", sentinel[0], sentinel[1], 0, 0)
    index_len = len(records)
    return bytes(records) + bytes(words) + bytes(xml), index_len, len(
        words
    ), len(xml)


def _split_streams(data: bytes, count: int) -> List[bytes]:
    if count <= 1 or not data:
        return [data]
    step = max(1, (len(data) + count - 1) // count)
    return [data[index : index + step] for index in range(0, len(data), step)]


def build_ld2_bytes(
    entries: Sequence[Tuple[Union[str, bytes], Union[str, bytes]]],
    *,
    version: Tuple[int, int] = (2, 5),
    dict_id: bytes = DEFAULT_DICT_ID,
    dict_type: int = 3,
    word_encoding: str = "utf-8",
    xml_encoding: str = "utf-8",
    streams: int = 2,
    flags: Optional[Sequence[int]] = None,
    refs: Optional[Sequence[Sequence[int]]] = None,
    permutation: str = "identity",
    prelude_size: int = 0x100,
    block_size: int = 16384,
    sentinel: Optional[Tuple[int, int]] = None,
) -> bytes:
    """Return a complete LD2 file as bytes."""

    if len(entries) < 1:
        raise ValueError("at least one entry is required")
    if len(dict_id) != 16:
        raise ValueError("dict_id must be 16 bytes")
    if flags is not None and len(flags) != len(entries):
        raise ValueError("flags length must match entries")
    if refs is not None and len(refs) != len(entries):
        raise ValueError("refs length must match entries")

    inflated, index_len, words_len, xml_len = _build_inflated(
        entries, word_encoding, xml_encoding, flags, refs, sentinel
    )

    chunks = _split_streams(inflated, streams)
    compressed = [zlib.compress(chunk) for chunk in chunks]
    ends: List[int] = []
    total = 0
    for piece in compressed:
        total += len(piece)
        ends.append(total)
    compressed_blob = b"".join(compressed)

    header = bytearray(0x60)
    header[0:4] = b"?LD2"
    header[0x14:0x18] = b"4321"
    struct.pack_into("<HH", header, 0x18, version[0], version[1])
    header[0x1C:0x2C] = dict_id
    struct.pack_into("<I", header, 0x2C, 1)
    struct.pack_into("<I", header, 0x30, 177)
    struct.pack_into("<I", header, 0x58, 1)
    struct.pack_into("<I", header, 0x5C, prelude_size)

    prelude = b"\x00" * prelude_size
    offset_data = 0x60 + prelude_size

    permutation_count = len(entries)
    if permutation == "identity":
        permutation_values = list(range(permutation_count))
    elif permutation == "reverse":
        permutation_values = list(range(permutation_count))[::-1]
    elif permutation == "invalid":
        permutation_values = [0] * permutation_count
    else:
        raise ValueError("unknown permutation mode {!r}".format(permutation))
    permutation_bytes = b"".join(
        struct.pack("<I", value) for value in permutation_values
    )

    if dict_type == 3:
        summary_start = offset_data
        prefix = b""
    else:
        summary_start = offset_data + 12
        prefix = struct.pack("<III", dict_type, 0, 0)

    comp_header = summary_start + 0x1C + len(permutation_bytes)
    compressed_header = struct.pack(
        "<III", len(inflated), block_size, 0
    ) + b"".join(struct.pack("<I", end) for end in ends)
    data_start = comp_header + len(compressed_header)
    limit = data_start + total

    summary = bytearray()
    summary += struct.pack("<I", dict_type)
    summary += struct.pack("<I", limit - (summary_start + 8))
    summary += struct.pack("<I", comp_header - (summary_start + 0x1C))
    summary += struct.pack("<I", index_len)
    summary += struct.pack("<I", words_len)
    summary += struct.pack("<I", xml_len)
    summary += struct.pack("<I", limit - comp_header)
    summary += permutation_bytes

    body = prefix + bytes(summary) + compressed_header + compressed_blob
    # Real files end one byte after the data limit.
    return bytes(header) + prelude + body + TRAILING_BYTE


def build_ld2(
    path: Path,
    entries: Sequence[Tuple[Union[str, bytes], Union[str, bytes]]],
    **options,
) -> Path:
    path = Path(path)
    path.write_bytes(build_ld2_bytes(entries, **options))
    return path


def patch_bytes(path: Path, offset: int, replacement: bytes) -> Path:
    path = Path(path)
    data = bytearray(path.read_bytes())
    data[offset : offset + len(replacement)] = replacement
    path.write_bytes(bytes(data))
    return path


def patch_u32(path: Path, offset: int, value: int) -> Path:
    return patch_bytes(path, offset, struct.pack("<I", value))


def _summary_base(data: bytes) -> int:
    offset_data = struct.unpack_from("<I", data, 0x5C)[0] + 0x60
    dict_type = struct.unpack_from("<I", data, offset_data)[0]
    if dict_type != 3:
        return struct.unpack_from("<I", data, offset_data + 4)[0] + offset_data + 12
    return offset_data


def find_comp_header(data: bytes) -> int:
    """Return the compressed-header offset of a builder-produced file."""

    base = _summary_base(data)
    return struct.unpack_from("<I", data, base + 8)[0] + base + 0x1C


def find_limit(data: bytes) -> int:
    base = _summary_base(data)
    return struct.unpack_from("<I", data, base + 4)[0] + base + 8


def find_data_start(data: bytes) -> int:
    comp_header = find_comp_header(data)
    limit = find_limit(data)
    pos = comp_header + 12
    while True:
        value = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        if pos + value >= limit:
            return pos
