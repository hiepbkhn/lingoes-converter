"""Parser for the Lingoes LD2 binary container.

The layout implemented here is documented in ``.commandcode/spec/spec.md``.
All integers in the container are little-endian.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Tuple

from .errors import Ld2FormatError, UnsupportedLd2Error

MAGIC = b"?LD2"
LDX_MAGIC = b"?LDX"
HEADER_SIZE = 0x60
RECORD_SIZE = 10
DEFAULT_MAX_INFLATED = 2 * 1024 ** 3
MAX_ENTRY_COUNT = 10_000_000
MAX_REFERENCES = 1000
_PERMUTATION_CHECK_LIMIT = 1_000_000

WarningFn = Callable[[str, str], None]


@dataclass(frozen=True)
class Ld2Info:
    """Metadata extracted from the LD2 file and summary block."""

    path: Path
    file_size: int
    version: Tuple[int, int]
    dict_id: str
    dict_type: int
    offset_data: int
    offset_index: int
    comp_header: int
    data_start: int
    limit: int
    index_len: int
    words_len: int
    xml_len: int
    total_inflated: int
    stream_count: int
    entry_count: int
    flags_counts: Dict[int, int]
    stream_ends: Tuple[int, ...] = ()
    comp_size: int = 0
    permutation_count: int = 0
    permutation_ok: bool = True

    @property
    def version_string(self) -> str:
        return "{}.{}".format(self.version[0], self.version[1])

    @property
    def record_count(self) -> int:
        return self.index_len // RECORD_SIZE


@dataclass(frozen=True)
class RawEntry:
    """One dictionary entry exactly as stored in the LD2 index."""

    index: int
    flags: int
    ref_indexes: Tuple[int, ...]
    word_bytes: bytes
    xml_bytes: bytes


def _u16(buf: bytes, offset: int, what: str = "value") -> int:
    if offset < 0 or offset + 2 > len(buf):
        raise Ld2FormatError(
            "{}: offset 0x{:X} lies outside the file".format(what, offset)
        )
    return struct.unpack_from("<H", buf, offset)[0]


def _u32(buf: bytes, offset: int, what: str = "value") -> int:
    if offset < 0 or offset + 4 > len(buf):
        raise Ld2FormatError(
            "{}: offset 0x{:X} lies outside the file".format(what, offset)
        )
    return struct.unpack_from("<I", buf, offset)[0]


def _read_stream_table(
    data: bytes, comp_header: int, limit: int
) -> Tuple[int, ...]:
    """Read the variable-length stream boundary table.

    The table has no explicit count. Each value is the end of a zlib stream,
    relative to the first byte after the table. The table ends when
    ``data_start + last_boundary == limit``.
    """

    pos = comp_header + 12
    boundaries: List[int] = []
    previous = 0
    while True:
        if pos + 4 > limit:
            raise Ld2FormatError(
                "stream table at 0x{:X} runs past the data limit 0x{:X}".format(
                    comp_header, limit
                )
            )
        value = _u32(data, pos, "stream boundary")
        pos += 4
        if value <= previous:
            raise Ld2FormatError(
                "stream boundary {} is not increasing: 0x{:X} after 0x{:X}".format(
                    len(boundaries), value, previous
                )
            )
        boundaries.append(value)
        previous = value
        if pos + value >= limit:
            break

    end = pos + boundaries[-1]
    if end != limit:
        raise Ld2FormatError(
            "final stream boundary ends at 0x{:X}, expected the data limit 0x{:X}".format(
                end, limit
            )
        )
    return tuple(boundaries)


def _validate_permutation(data: bytes, start: int, count: int) -> bool:
    if count <= 0 or count > _PERMUTATION_CHECK_LIMIT:
        return True
    seen = bytearray(count)
    for i in range(count):
        value = struct.unpack_from("<I", data, start + 4 * i)[0]
        if value >= count or seen[value]:
            return False
        seen[value] = 1
    return True


def _parse_info(
    data: bytes, path: Path, max_inflated_size: int
) -> Ld2Info:
    size = len(data)
    if size < HEADER_SIZE:
        raise Ld2FormatError(
            "file is too small to be an LD2 dictionary ({} bytes)".format(size)
        )

    magic = data[:4]
    if magic == LDX_MAGIC:
        raise UnsupportedLd2Error(
            "LDX dictionaries are not supported",
            hint="This tool converts .ld2 dictionaries only.",
        )
    if magic != MAGIC:
        raise Ld2FormatError(
            "not a Lingoes LD2 file (magic is {!r})".format(magic)
        )

    major = _u16(data, 0x18, "dictionary version")
    minor = _u16(data, 0x1A, "dictionary version")
    dict_id = data[0x1C:0x2C].hex()
    offset_data = _u32(data, 0x5C, "summary offset") + HEADER_SIZE
    if not (HEADER_SIZE <= offset_data < size):
        raise Ld2FormatError(
            "summary offset 0x{:X} lies outside the file".format(offset_data)
        )

    base = offset_data
    dict_type = _u32(data, base, "dictionary type")
    if dict_type != 3:
        alternate = _u32(data, base + 4, "alternate header") + base + 12
        if alternate + 0x1C > size:
            raise UnsupportedLd2Error(
                "dictionary type {} at 0x{:X} is not supported".format(
                    dict_type, base
                ),
                hint="Only normal dictionaries (type 3) are supported.",
            )
        base = alternate

    if base + 0x1C > size:
        raise Ld2FormatError(
            "summary block at 0x{:X} is truncated".format(base)
        )

    limit = _u32(data, base + 4, "data limit") + base + 8
    offset_index = base + 0x1C
    comp_header = _u32(data, base + 8, "compressed header offset") + offset_index
    index_len = _u32(data, base + 12, "index length")
    words_len = _u32(data, base + 16, "word length")
    xml_len = _u32(data, base + 20, "xml length")
    comp_size = _u32(data, base + 24, "compressed size")

    if index_len % RECORD_SIZE != 0:
        raise Ld2FormatError(
            "index length {} is not a multiple of {}".format(index_len, RECORD_SIZE)
        )
    if index_len <= 0 or words_len <= 0 or xml_len <= 0:
        raise UnsupportedLd2Error(
            "this file does not contain a readable dictionary",
            hint="The dictionary sections are empty.",
        )

    record_count = index_len // RECORD_SIZE
    entry_count = record_count - 1
    if entry_count <= 0:
        raise UnsupportedLd2Error(
            "this file does not contain a readable dictionary",
            hint="The dictionary has no entries.",
        )
    if entry_count > MAX_ENTRY_COUNT:
        raise UnsupportedLd2Error(
            "dictionary has {:,} entries, above the supported maximum of {:,}".format(
                entry_count, MAX_ENTRY_COUNT
            )
        )

    if comp_header < offset_index or comp_header + 12 > size:
        raise Ld2FormatError(
            "compressed header offset 0x{:X} is invalid".format(comp_header)
        )
    if limit > size or limit <= comp_header:
        raise Ld2FormatError(
            "data limit 0x{:X} is invalid (file size 0x{:X}, header 0x{:X})".format(
                limit, size, comp_header
            )
        )
    # ``comp_size`` is informational only; the limit and stream table are
    # authoritative. The CLI reports a mismatch as a diagnostic warning.

    permutation_count = (comp_header - offset_index) // 4
    permutation_ok = _validate_permutation(data, offset_index, permutation_count)

    total_inflated = _u32(data, comp_header, "total inflated size")
    expected_total = index_len + words_len + xml_len
    if total_inflated != expected_total:
        raise Ld2FormatError(
            "declared inflated size {} does not match the section sizes {}".format(
                total_inflated, expected_total
            )
        )
    if total_inflated > max_inflated_size:
        raise UnsupportedLd2Error(
            "dictionary inflates to {} bytes, above the limit of {} bytes".format(
                total_inflated, max_inflated_size
            ),
            hint="Raise --max-inflated-size if this is intentional.",
        )

    stream_ends = _read_stream_table(data, comp_header, limit)

    return Ld2Info(
        path=path,
        file_size=size,
        version=(major, minor),
        dict_id=dict_id,
        dict_type=dict_type,
        offset_data=offset_data,
        offset_index=offset_index,
        comp_header=comp_header,
        data_start=comp_header + 12 + 4 * len(stream_ends),
        limit=limit,
        index_len=index_len,
        words_len=words_len,
        xml_len=xml_len,
        total_inflated=total_inflated,
        stream_count=len(stream_ends),
        entry_count=entry_count,
        flags_counts={},
        stream_ends=stream_ends,
        comp_size=comp_size,
        permutation_count=permutation_count,
        permutation_ok=permutation_ok,
    )


def read_info(
    path: Path, *, max_inflated_size: int = DEFAULT_MAX_INFLATED
) -> Ld2Info:
    """Parse the LD2 header and section table without decompressing data."""

    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise Ld2FormatError(
            "cannot read {}: {}".format(path, exc.strerror or exc)
        )
    return _parse_info(data, path, max_inflated_size)


class Ld2File:
    """Random access to the inflated LD2 sections.

    The whole inflated payload is kept in memory for the lifetime of the
    object. This is simple and fast; see the specification's performance
    notes for the intended input sizes.
    """

    def __init__(
        self,
        path: Path,
        *,
        max_inflated_size: int = DEFAULT_MAX_INFLATED,
        info: Optional[Ld2Info] = None,
    ) -> None:
        self.path = Path(path)
        try:
            self.data = self.path.read_bytes()
        except OSError as exc:
            raise Ld2FormatError(
                "cannot read {}: {}".format(self.path, exc.strerror or exc)
            )
        self.info = info or _parse_info(self.data, self.path, max_inflated_size)
        self.inflated = self._inflate()
        self._validate_sentinel()

        flags: Dict[int, int] = {}
        inflated = self.inflated
        for index in range(self.info.entry_count):
            flag = inflated[index * RECORD_SIZE + 8]
            flags[flag] = flags.get(flag, 0) + 1
        self.info = replace(self.info, flags_counts=flags)

    # -- inflated access -------------------------------------------------

    def _inflate(self) -> bytes:
        info = self.info
        pieces: List[bytes] = []
        produced = 0
        remaining = info.total_inflated
        previous = info.data_start

        for index, end in enumerate(info.stream_ends):
            current = info.data_start + end
            chunk = self.data[previous:current]
            start_offset = previous
            previous = current
            decompressor = zlib.decompressobj()
            try:
                piece = decompressor.decompress(chunk, remaining + 1)
            except zlib.error as exc:
                raise Ld2FormatError(
                    "stream {} at 0x{:X} could not be decompressed: {}".format(
                        index, start_offset, exc
                    )
                )
            if len(piece) > remaining:
                raise Ld2FormatError(
                    "stream {} exceeds the declared inflated size of {} bytes".format(
                        index, info.total_inflated
                    )
                )
            if decompressor.unconsumed_tail:
                raise Ld2FormatError(
                    "stream {} produces more data than the declared inflated size".format(
                        index
                    )
                )
            if not decompressor.eof:
                raise Ld2FormatError(
                    "stream {} at 0x{:X} is truncated".format(index, start_offset)
                )
            produced += len(piece)
            remaining -= len(piece)
            pieces.append(piece)

        if produced != info.total_inflated:
            raise Ld2FormatError(
                "inflated data is {} bytes, expected {}".format(
                    produced, info.total_inflated
                )
            )
        return b"".join(pieces)

    def _validate_sentinel(self) -> None:
        info = self.info
        offset = (info.record_count - 1) * RECORD_SIZE
        word_start, xml_start = struct.unpack_from("<II", self.inflated, offset)
        if word_start != info.words_len or xml_start != info.xml_len:
            raise Ld2FormatError(
                "sentinel starts ({}, {}) do not match section lengths ({}, {})".format(
                    word_start, xml_start, info.words_len, info.xml_len
                )
            )

    # -- entries ---------------------------------------------------------

    def entry_range(self, index: int) -> Tuple[int, int, int, int, int, int]:
        """Return ``(word_start, word_end, xml_start, xml_end, flags, refs)``."""

        if not 0 <= index < self.info.entry_count:
            raise Ld2FormatError(
                "entry index {} is out of range (0..{})".format(
                    index, self.info.entry_count - 1
                )
            )
        inflated = self.inflated
        offset = index * RECORD_SIZE
        word_start, xml_start = struct.unpack_from("<II", inflated, offset)
        flags = inflated[offset + 8]
        ref_count = inflated[offset + 9]
        word_end, xml_end = struct.unpack_from("<II", inflated, offset + RECORD_SIZE)
        return word_start, word_end, xml_start, xml_end, flags, ref_count

    def raw_xml(self, index: int) -> bytes:
        """Return the raw XML fragment for one record, without reference expansion."""

        word_start, word_end, xml_start, xml_end, _flags, ref_count = (
            self.entry_range(index)
        )
        info = self.info
        if (
            word_start > word_end
            or word_end > info.words_len
            or xml_start > xml_end
            or xml_end > info.xml_len
            or word_start + 4 * ref_count > word_end
        ):
            raise Ld2FormatError(
                "entry {} has invalid section ranges".format(index)
            )
        base = info.index_len + info.words_len
        return self.inflated[base + xml_start : base + xml_end]

    def iter_raw_entries(self, warn: Optional[WarningFn] = None) -> Iterator[RawEntry]:
        """Yield entries in source order.

        A structurally broken entry is skipped with a warning when ``warn`` is
        provided; without it the first problem raises ``Ld2FormatError``.
        """

        info = self.info
        inflated = self.inflated
        words_base = info.index_len
        xml_base = info.index_len + info.words_len

        for index in range(info.entry_count):
            offset = index * RECORD_SIZE
            word_start, xml_start = struct.unpack_from("<II", inflated, offset)
            flags = inflated[offset + 8]
            ref_count = inflated[offset + 9]
            word_end, xml_end = struct.unpack_from(
                "<II", inflated, offset + RECORD_SIZE
            )

            problem = None
            if ref_count > MAX_REFERENCES:
                problem = "entry {} has {} references (maximum {})".format(
                    index, ref_count, MAX_REFERENCES
                )
            elif not (
                0 <= word_start <= word_end <= info.words_len
                and 0 <= xml_start <= xml_end <= info.xml_len
                and word_start + 4 * ref_count <= word_end
            ):
                problem = "entry {} has section ranges outside its sections".format(
                    index
                )

            if problem is not None:
                if warn is None:
                    raise Ld2FormatError(problem)
                warn("entry", problem)
                continue

            refs: Tuple[int, ...] = ()
            if ref_count:
                refs = struct.unpack_from(
                    "<{}I".format(ref_count), inflated, words_base + word_start
                )
            word_bytes = inflated[
                words_base + word_start + 4 * ref_count : words_base + word_end
            ]
            xml_bytes = inflated[xml_base + xml_start : xml_base + xml_end]
            yield RawEntry(
                index=index,
                flags=flags,
                ref_indexes=refs,
                word_bytes=word_bytes,
                xml_bytes=xml_bytes,
            )

    def iter_entries(self, warn: Optional[WarningFn] = None) -> Iterator[RawEntry]:
        """Alias for :meth:`iter_raw_entries`."""

        return self.iter_raw_entries(warn)


def iter_raw_entries(
    path: Path,
    info: Optional[Ld2Info] = None,
    *,
    max_inflated_size: int = DEFAULT_MAX_INFLATED,
    warn: Optional[WarningFn] = None,
) -> Iterator[RawEntry]:
    """Convenience wrapper around :class:`Ld2File` for one-pass iteration."""

    reader = Ld2File(path, max_inflated_size=max_inflated_size, info=info)
    return reader.iter_raw_entries(warn)
