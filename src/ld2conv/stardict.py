"""StarDict writer and an independent reader used for validation."""

from __future__ import annotations

import os
import shutil
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .errors import OutputError, UnsupportedLd2Error

IFO_MAGIC = "StarDict's dict ifo file"
MAX_WORD_BYTES = 255
MAX_U32 = 0xFFFFFFFF


@dataclass
class Entry:
    """A logical dictionary entry."""

    headword: str
    definition: str
    synonyms: List[str] = field(default_factory=list)
    source_index: int = -1


@dataclass(frozen=True)
class WriteResult:
    output_dir: Path
    ifo_path: Path
    idx_path: Path
    dict_path: Path
    syn_path: Optional[Path]
    wordcount: int
    synwordcount: int
    idx_size: int
    dict_size: int
    duplicates_merged: int


@dataclass(frozen=True)
class StardictData:
    ifo: Dict[str, str]
    records: List[Tuple[str, int, int]]
    dict_data: bytes
    synonyms: List[Tuple[str, int]]


def stardict_key(word: str) -> Tuple[bytes, bytes]:
    """Sort key equivalent to StarDict's ``stardict_strcmp``.

    ASCII letters compare case-insensitively first; remaining differences are
    resolved bytewise on the UTF-8 form.
    """

    encoded = word.encode("utf-8")
    folded = bytes(
        value + 32 if 0x41 <= value <= 0x5A else value for value in encoded
    )
    return folded, encoded


def _encode_word(word: str, *, context: str) -> bytes:
    encoded = word.encode("utf-8")
    if b"\x00" in encoded:
        raise OutputError("{} contains a NUL byte".format(context))
    if len(encoded) > MAX_WORD_BYTES:
        raise OutputError(
            "{} is {} bytes; StarDict words must be under {} bytes".format(
                context, len(encoded), MAX_WORD_BYTES + 1
            )
        )
    return encoded


def _merge_definitions(first: str, second: str) -> str:
    if not first:
        return second
    if not second:
        return first
    lines = first.split("\n")
    seen = set(lines)
    for line in second.split("\n"):
        if line not in seen:
            lines.append(line)
            seen.add(line)
    return "\n".join(lines)


def _merge_sorted(entries: List[Entry]) -> Tuple[List[Entry], int]:
    merged: List[Entry] = []
    duplicates = 0
    for entry in entries:
        if merged and merged[-1].headword == entry.headword:
            previous = merged[-1]
            previous.definition = _merge_definitions(
                previous.definition, entry.definition
            )
            for synonym in entry.synonyms:
                if synonym != previous.headword and synonym not in previous.synonyms:
                    previous.synonyms.append(synonym)
            if previous.source_index < 0:
                previous.source_index = entry.source_index
            duplicates += 1
            continue
        merged.append(
            Entry(
                headword=entry.headword,
                definition=entry.definition,
                synonyms=list(entry.synonyms),
                source_index=entry.source_index,
            )
        )
    return merged, duplicates


def _write_dict(
    path: Path, entries: List[Entry], large_file: bool
) -> Tuple[int, List[Tuple[str, int, int]]]:
    offset = 0
    records: List[Tuple[str, int, int]] = []
    with path.open("wb") as handle:
        for entry in entries:
            data = entry.definition.encode("utf-8")
            if not large_file and offset + len(data) > MAX_U32:
                raise UnsupportedLd2Error(
                    "the output .dict would exceed the 4 GiB StarDict 2.4.2 limit",
                    hint="Re-run with --large-file to write StarDict 3.0.0.",
                )
            handle.write(data)
            records.append((entry.headword, offset, len(data)))
            offset += len(data)
    return offset, records


def _write_idx(
    path: Path,
    records: List[Tuple[str, int, int]],
    large_file: bool,
) -> int:
    with path.open("wb") as handle:
        for word, offset, size in records:
            handle.write(_encode_word(word, context="headword {!r}".format(word)))
            handle.write(b"\x00")
            if large_file:
                handle.write(struct.pack(">Q", offset))
            else:
                handle.write(struct.pack(">I", offset))
            handle.write(struct.pack(">I", size))
    return path.stat().st_size


def _build_synonyms(entries: List[Entry]) -> List[Tuple[str, int]]:
    pairs: List[Tuple[str, int]] = []
    for index, entry in enumerate(entries):
        seen = set()
        for synonym in entry.synonyms:
            synonym = synonym.strip()
            if not synonym or synonym == entry.headword or synonym in seen:
                continue
            encoded = synonym.encode("utf-8")
            if len(encoded) > MAX_WORD_BYTES:
                synonym = encoded[:MAX_WORD_BYTES].decode("utf-8", "ignore")
                if not synonym:
                    continue
            seen.add(synonym)
            pairs.append((synonym, index))

    pairs.sort(key=lambda pair: (stardict_key(pair[0]), pair[1]))
    deduped: List[Tuple[str, int]] = []
    for pair in pairs:
        if deduped and deduped[-1] == pair:
            continue
        deduped.append(pair)
    return deduped


def _write_syn(path: Path, pairs: List[Tuple[str, int]]) -> int:
    with path.open("wb") as handle:
        for synonym, index in pairs:
            handle.write(_encode_word(synonym, context="synonym {!r}".format(synonym)))
            handle.write(b"\x00")
            handle.write(struct.pack(">I", index))
    return path.stat().st_size


def _ifo_text(
    *,
    wordcount: int,
    idx_size: int,
    bookname: str,
    description: str,
    date: str,
    same_type: str,
    large_file: bool,
    synwordcount: int,
) -> str:
    lines = [IFO_MAGIC]
    lines.append("version={}".format("3.0.0" if large_file else "2.4.2"))
    if large_file:
        lines.append("idxoffsetbits=64")
    lines.append("wordcount={}".format(wordcount))
    lines.append("idxfilesize={}".format(idx_size))
    lines.append("bookname={}".format(_single_line(bookname)))
    lines.append("description={}".format(_single_line(description)))
    lines.append("date={}".format(date))
    lines.append("sametypesequence={}".format(same_type))
    if synwordcount:
        lines.append("synwordcount={}".format(synwordcount))
    return "\n".join(lines) + "\n"


def _single_line(value: str) -> str:
    return " ".join(value.replace("\r", "\n").split("\n")).strip()


def _publish(temporary: Path, target: Path, force: bool) -> None:
    backup: Optional[Path] = None
    try:
        if target.exists():
            if not force:
                raise OutputError(
                    "output path already exists: {}".format(target),
                    hint="Pass --force to replace it.",
                )
            backup = Path(
                tempfile.mkdtemp(
                    dir=str(target.parent), prefix=".{}.".format(target.name) + "bak-"
                )
            )
            backup.rmdir()
            os.replace(str(target), str(backup))
        try:
            os.replace(str(temporary), str(target))
        except OSError:
            if backup is not None and not target.exists():
                os.replace(str(backup), str(target))
                backup = None
            raise
    finally:
        if backup is not None:
            shutil.rmtree(str(backup), ignore_errors=True)


def write_stardict(
    entries: Iterable[Entry],
    output_dir: Path,
    *,
    basename: Optional[str] = None,
    bookname: str,
    description: str,
    date: str,
    format: str = "text",
    merge_duplicates: bool = True,
    synonyms: bool = True,
    large_file: bool = False,
    force: bool = False,
) -> WriteResult:
    """Write a complete StarDict dictionary directory.

    The output is built in a temporary directory next to the target and moved
    into place only after an independent readback validation succeeds.
    """

    output_dir = Path(output_dir)
    if format not in ("text", "html"):
        raise OutputError("unknown definition format {!r}".format(format))
    if basename is None:
        basename = output_dir.name
    if (
        not basename
        or basename in (".", "..")
        or "/" in basename
        or "\\" in basename
        or "\x00" in basename
    ):
        raise OutputError(
            "invalid output basename {!r}".format(basename),
            hint="Use a plain file name without path separators.",
        )
    if output_dir.exists():
        if not force:
            raise OutputError(
                "output path already exists: {}".format(output_dir),
                hint="Pass --force to replace it.",
            )
        if not output_dir.is_dir():
            raise OutputError(
                "output path exists and is not a directory: {}".format(output_dir)
            )

    work = sorted(
        list(entries),
        key=lambda entry: (stardict_key(entry.headword), entry.source_index),
    )
    duplicates = 0
    if merge_duplicates:
        work, duplicates = _merge_sorted(work)

    if not work:
        raise OutputError("there are no entries to write")

    parent = output_dir.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OutputError(
            "cannot create output directory {}: {}".format(parent, exc.strerror or exc)
        )

    temporary = Path(
        tempfile.mkdtemp(dir=str(parent), prefix=".{}.".format(output_dir.name) + "tmp-")
    )
    try:
        dict_path = temporary / "{}.dict".format(basename)
        idx_path = temporary / "{}.idx".format(basename)
        syn_path = temporary / "{}.syn".format(basename)
        ifo_path = temporary / "{}.ifo".format(basename)

        dict_size, records = _write_dict(dict_path, work, large_file)
        idx_size = _write_idx(idx_path, records, large_file)

        syn_pairs = _build_synonyms(work) if synonyms else []
        if syn_pairs:
            _write_syn(syn_path, syn_pairs)
        elif syn_path.exists():
            syn_path.unlink()

        ifo_text = _ifo_text(
            wordcount=len(records),
            idx_size=idx_size,
            bookname=bookname,
            description=description,
            date=date,
            same_type="h" if format == "html" else "m",
            large_file=large_file,
            synwordcount=len(syn_pairs),
        )
        ifo_path.write_text(ifo_text, encoding="utf-8", newline="\n")

        data = read_stardict(temporary)
        _validate_data(data, expect_synonyms=bool(syn_pairs))

        final_ifo = output_dir / "{}.ifo".format(basename)
        final_idx = output_dir / "{}.idx".format(basename)
        final_dict = output_dir / "{}.dict".format(basename)
        final_syn = output_dir / "{}.syn".format(basename)

        _publish(temporary, output_dir, force)
        temporary = None  # type: ignore[assignment]

        return WriteResult(
            output_dir=output_dir,
            ifo_path=final_ifo,
            idx_path=final_idx,
            dict_path=final_dict,
            syn_path=final_syn if syn_pairs else None,
            wordcount=len(records),
            synwordcount=len(syn_pairs),
            idx_size=idx_size,
            dict_size=dict_size,
            duplicates_merged=duplicates,
        )
    except BaseException:
        if temporary is not None:
            shutil.rmtree(str(temporary), ignore_errors=True)
        raise


# -- independent reader --------------------------------------------------


def read_ifo(path: Path) -> Dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise OutputError(
            "cannot read {}: {}".format(path, exc.strerror or exc)
        )
    lines = text.splitlines()
    if not lines or lines[0].strip() != IFO_MAGIC:
        raise OutputError("{} is not a StarDict .ifo file".format(path))
    result: Dict[str, str] = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        if "=" not in line:
            raise OutputError("malformed .ifo line: {!r}".format(line))
        key, value = line.split("=", 1)
        result[key.strip()] = value
    return result


def read_stardict(directory: Path) -> StardictData:
    """Parse a StarDict directory independently of the writer's state."""

    directory = Path(directory)
    ifos = sorted(directory.glob("*.ifo"))
    if len(ifos) != 1:
        raise OutputError(
            "expected exactly one .ifo in {}, found {}".format(directory, len(ifos))
        )
    ifo_path = ifos[0]
    ifo = read_ifo(ifo_path)
    base = ifo_path.with_suffix("")

    version = ifo.get("version", "")
    if "wordcount" not in ifo or "idxfilesize" not in ifo:
        raise OutputError(".ifo is missing wordcount or idxfilesize")
    try:
        wordcount = int(ifo["wordcount"])
        expected_idx_size = int(ifo["idxfilesize"])
    except ValueError:
        raise OutputError(".ifo contains non-integer counts")

    large = ifo.get("idxoffsetbits") == "64" or version.startswith("3.")
    offset_size = 8 if large else 4

    idx_path = base.with_suffix(".idx")
    dict_path = base.with_suffix(".dict")
    try:
        idx = idx_path.read_bytes()
        dict_data = dict_path.read_bytes()
    except OSError as exc:
        raise OutputError(
            "cannot read dictionary files: {}".format(exc.strerror or exc)
        )

    if len(idx) != expected_idx_size:
        raise OutputError(
            ".idx size is {}, .ifo declares {}".format(len(idx), expected_idx_size)
        )

    records: List[Tuple[str, int, int]] = []
    position = 0
    while position < len(idx):
        terminator = idx.find(b"\x00", position)
        if terminator < 0:
            raise OutputError("unterminated headword in .idx at byte {}".format(position))
        raw_word = idx[position:terminator]
        try:
            word = raw_word.decode("utf-8")
        except UnicodeDecodeError:
            raise OutputError("headword in .idx is not valid UTF-8")
        position = terminator + 1
        if position + offset_size + 4 > len(idx):
            raise OutputError("truncated .idx record for {!r}".format(word))
        if large:
            offset = struct.unpack_from(">Q", idx, position)[0]
        else:
            offset = struct.unpack_from(">I", idx, position)[0]
        position += offset_size
        size = struct.unpack_from(">I", idx, position)[0]
        position += 4
        records.append((word, offset, size))

    if len(records) != wordcount:
        raise OutputError(
            ".idx has {} records, .ifo declares {}".format(len(records), wordcount)
        )

    synonyms: List[Tuple[str, int]] = []
    syn_path = base.with_suffix(".syn")
    if "synwordcount" in ifo:
        try:
            expected_syn = int(ifo["synwordcount"])
        except ValueError:
            raise OutputError(".ifo synwordcount is not an integer")
        try:
            syn_data = syn_path.read_bytes()
        except OSError:
            raise OutputError(".ifo declares synonyms but .syn is missing")
        position = 0
        while position < len(syn_data):
            terminator = syn_data.find(b"\x00", position)
            if terminator < 0:
                raise OutputError("unterminated synonym at byte {}".format(position))
            try:
                synonym = syn_data[position:terminator].decode("utf-8")
            except UnicodeDecodeError:
                raise OutputError("synonym is not valid UTF-8")
            position = terminator + 1
            if position + 4 > len(syn_data):
                raise OutputError("truncated .syn record for {!r}".format(synonym))
            target = struct.unpack_from(">I", syn_data, position)[0]
            position += 4
            synonyms.append((synonym, target))
        if len(synonyms) != expected_syn:
            raise OutputError(
                ".syn has {} records, .ifo declares {}".format(
                    len(synonyms), expected_syn
                )
            )

    return StardictData(
        ifo=ifo, records=records, dict_data=dict_data, synonyms=synonyms
    )


def _validate_data(data: StardictData, *, expect_synonyms: bool) -> None:
    previous: Optional[Tuple[bytes, bytes]] = None
    expected_offset = 0
    for word, offset, size in data.records:
        key = stardict_key(word)
        if previous is not None and key < previous:
            raise OutputError("the .idx is not sorted near {!r}".format(word))
        previous = key
        if offset != expected_offset:
            raise OutputError(
                "the .dict is not contiguous at {!r} (offset {}, expected {})".format(
                    word, offset, expected_offset
                )
            )
        end = offset + size
        if end > len(data.dict_data):
            raise OutputError("definition for {!r} lies outside .dict".format(word))
        try:
            data.dict_data[offset:end].decode("utf-8")
        except UnicodeDecodeError:
            raise OutputError("definition for {!r} is not valid UTF-8".format(word))
        expected_offset = end
    if expected_offset != len(data.dict_data):
        raise OutputError(
            ".dict has {} trailing bytes".format(len(data.dict_data) - expected_offset)
        )

    required = {
        "version",
        "wordcount",
        "idxfilesize",
        "bookname",
        "description",
        "date",
        "sametypesequence",
    }
    missing = required - set(data.ifo)
    if missing:
        raise OutputError(
            ".ifo is missing required keys: {}".format(", ".join(sorted(missing)))
        )
    if data.ifo["sametypesequence"] not in ("m", "h"):
        raise OutputError(
            "unsupported sametypesequence {!r}".format(data.ifo["sametypesequence"])
        )

    if expect_synonyms and not data.synonyms:
        raise OutputError("expected synonyms but none were written")
    for synonym, target in data.synonyms:
        if target >= len(data.records):
            raise OutputError(
                "synonym {!r} points outside the .idx".format(synonym)
            )
    syn_keys = [stardict_key(synonym) for synonym, _ in data.synonyms]
    if syn_keys != sorted(syn_keys):
        raise OutputError("the .syn file is not sorted")


def validate_stardict(directory: Path) -> None:
    """Read back a dictionary and raise ``OutputError`` if it is malformed."""

    data = read_stardict(directory)
    _validate_data(data, expect_synonyms=bool(data.synonyms))
