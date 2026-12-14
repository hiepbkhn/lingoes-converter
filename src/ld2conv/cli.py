"""Command-line interface for ld2conv."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from . import __version__
from .convert import build_entries
from .encodings import display_name
from .errors import Ld2Error, Ld2FormatError, OutputError, UnsupportedLd2Error
from .ld2 import Ld2File
from .stardict import write_stardict

_SIZE_RE = re.compile(r"^(\d+)\s*([KMG]?)$", re.IGNORECASE)
_DATE_RE = re.compile(r"^\d{4}\.\d{2}\.\d{2}$")
_SIZE_UNITS = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}


class Reporter:
    """Collects warnings and prints a bounded number of each kind."""

    limit_per_kind = 20

    def __init__(self, quiet: bool = False) -> None:
        self.quiet = quiet
        self.counts: Counter = Counter()
        self.printed: Counter = Counter()

    def warn(self, kind: str, message: str) -> None:
        self.counts[kind] += 1
        if self.quiet:
            return
        if self.printed[kind] < self.limit_per_kind:
            print("warning: {}".format(message), file=sys.stderr)
            self.printed[kind] += 1

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def finish(self) -> None:
        if self.quiet:
            return
        for kind, count in sorted(self.counts.items()):
            hidden = count - self.printed[kind]
            if hidden > 0:
                print(
                    "... ({} more {} warning{})".format(
                        hidden, kind, "" if hidden == 1 else "s"
                    ),
                    file=sys.stderr,
                )


def parse_size(value: str) -> int:
    match = _SIZE_RE.match(value.strip())
    if not match:
        raise OutputError(
            "invalid size {!r}".format(value),
            hint="Use a number with an optional K, M or G suffix.",
        )
    number, unit = match.groups()
    return int(number) * _SIZE_UNITS[unit.upper()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ld2conv",
        description="Convert a Lingoes LD2 dictionary to StarDict.",
    )
    parser.add_argument("input", type=Path, help="input .ld2 file")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        help="output directory (default: <input parent>/<input stem>.stardict)",
    )
    parser.add_argument(
        "--basename",
        help="base name for the .ifo/.idx/.dict/.syn files",
    )
    parser.add_argument("--bookname", help="StarDict book name")
    parser.add_argument(
        "--format",
        choices=("text", "html"),
        default="text",
        help="definition format (default: text)",
    )
    parser.add_argument("--word-encoding", help="headword encoding override")
    parser.add_argument(
        "--definition-encoding", help="definition encoding override"
    )
    parser.add_argument(
        "--normalize",
        choices=("none", "NFC", "NFKC"),
        default="none",
        help="Unicode normalization applied after decoding (default: none)",
    )
    parser.add_argument(
        "--merge-duplicates",
        dest="merge_duplicates",
        action="store_true",
        default=True,
        help="merge duplicate headwords (default)",
    )
    parser.add_argument(
        "--no-merge-duplicates",
        dest="merge_duplicates",
        action="store_false",
        help="write duplicate headwords as separate records",
    )
    parser.add_argument(
        "--synonyms",
        dest="synonyms",
        action="store_true",
        default=True,
        help="write .syn for main|alt headwords (default)",
    )
    parser.add_argument(
        "--no-synonyms",
        dest="synonyms",
        action="store_false",
        help="discard alternate words",
    )
    parser.add_argument(
        "--max-word-bytes",
        type=int,
        default=255,
        help="truncate longer headwords (default: 255)",
    )
    parser.add_argument(
        "--max-inflated-size",
        default="2G",
        help="refuse dictionaries inflating beyond this size (default: 2G)",
    )
    parser.add_argument(
        "--large-file",
        action="store_true",
        help="write StarDict 3.0.0 with 64-bit offsets",
    )
    parser.add_argument(
        "--date", help=".ifo date as YYYY.MM.DD (default: today or SOURCE_DATE_EPOCH)"
    )
    parser.add_argument("--description", help="override the .ifo description")
    parser.add_argument(
        "--force", action="store_true", help="replace an existing output directory"
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="parse and report without writing output",
    )
    parser.add_argument(
        "--json", action="store_true", help="print a JSON summary on stdout"
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="only print errors"
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="increase diagnostic output (repeat for more)",
    )
    parser.add_argument(
        "--version", action="version", version="%(prog)s {}".format(__version__)
    )
    return parser


def sanitize_basename(name: str) -> str:
    cleaned = "".join(
        "_"
        if char in "/\\" or char == "\x00" or ord(char) < 32
        else char
        for char in name
    )
    cleaned = cleaned.strip(" .")
    return cleaned or "dictionary"


def validate_basename(name: str) -> str:
    if (
        not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or "\x00" in name
        or Path(name).is_absolute()
    ):
        raise OutputError(
            "invalid basename {!r}".format(name),
            hint="Use a plain file name without path separators.",
        )
    return name


def resolve_date(value: Optional[str]) -> str:
    if value:
        if not _DATE_RE.match(value):
            raise OutputError(
                "invalid date {!r}".format(value),
                hint="Use YYYY.MM.DD, for example 2026.12.14.",
            )
        return value
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        try:
            moment = datetime.fromtimestamp(int(epoch), tz=timezone.utc)
        except (ValueError, OSError):
            raise OutputError(
                "invalid SOURCE_DATE_EPOCH {!r}".format(epoch),
                hint="Use a Unix timestamp in seconds.",
            )
        return moment.strftime("%Y.%m.%d")
    return datetime.now().strftime("%Y.%m.%d")


def _print_verbose_header(reader: Ld2File, verbosity: int) -> None:
    info = reader.info
    print(
        "LD2 header: version {}, type {}, id {}".format(
            info.version_string, info.dict_type, info.dict_id
        ),
        file=sys.stderr,
    )
    print(
        "Sections: index {:,} B, words {:,} B, xml {:,} B, inflated {:,} B".format(
            info.index_len, info.words_len, info.xml_len, info.total_inflated
        ),
        file=sys.stderr,
    )
    print(
        "Streams: {} from 0x{:X} to 0x{:X}".format(
            info.stream_count, info.data_start, info.limit
        ),
        file=sys.stderr,
    )
    if verbosity >= 2:
        print(
            "Entries: {:,}; flags: {}".format(
                info.entry_count,
                ", ".join(
                    "{}={:,}".format(flag, count)
                    for flag, count in sorted(info.flags_counts.items())
                ),
            ),
            file=sys.stderr,
        )


def _description_for(path: Path, reader: Ld2File) -> str:
    info = reader.info
    return 'Converted from "{}" (Lingoes LD2 version {}, id {})'.format(
        path.name, info.version_string, info.dict_id
    )


def _summary_files(result) -> Dict[str, int]:
    return {
        "ifo": result.ifo_path.stat().st_size,
        "idx": result.idx_size,
        "dict": result.dict_size,
        "syn": result.synwordcount and result.syn_path.stat().st_size or 0,
    }


def _run(args: argparse.Namespace, reporter: Reporter, started: float) -> int:
    input_path: Path = args.input
    if not input_path.exists():
        raise Ld2FormatError("input file not found: {}".format(input_path))
    if not input_path.is_file():
        raise Ld2FormatError("input path is not a file: {}".format(input_path))
    if input_path.suffix.lower() == ".ldx":
        raise UnsupportedLd2Error(
            "LDX dictionaries are not supported",
            hint="This tool converts .ld2 dictionaries only.",
        )

    if args.max_word_bytes <= 0 or args.max_word_bytes > 255:
        raise OutputError(
            "--max-word-bytes must be between 1 and 255",
            hint="StarDict words must be under 256 bytes.",
        )

    max_inflated = parse_size(args.max_inflated_size)
    date = resolve_date(args.date)

    stem = input_path.stem
    basename = (
        validate_basename(args.basename)
        if args.basename
        else sanitize_basename(stem)
    )
    output_dir = args.output_dir or (input_path.parent / "{}.stardict".format(stem))
    bookname = args.bookname or stem

    reader = Ld2File(input_path, max_inflated_size=max_inflated)
    if reader.info.version[0] != 2:
        reporter.warn(
            "version",
            "LD2 version {} is not 2.x; parsing best-effort".format(
                reader.info.version_string
            ),
        )
    if reader.info.comp_size != reader.info.limit - reader.info.comp_header:
        reporter.warn(
            "header",
            "compressed size field {} does not match the data span {}".format(
                reader.info.comp_size,
                reader.info.limit - reader.info.comp_header,
            ),
        )
    if not reader.info.permutation_ok:
        reporter.warn(
            "header", "the permutation table is not a permutation; ignoring it"
        )
    if reader.info.permutation_count != reader.info.entry_count:
        reporter.warn(
            "header",
            "permutation table has {} values for {} entries".format(
                reader.info.permutation_count, reader.info.entry_count
            ),
        )
    if args.verbose:
        _print_verbose_header(reader, args.verbose)

    conversion = build_entries(
        reader,
        format=args.format,
        word_encoding=args.word_encoding,
        definition_encoding=args.definition_encoding,
        normalize=args.normalize,
        max_word_bytes=args.max_word_bytes,
        warn=reporter.warn,
    )

    description = args.description or _description_for(input_path, reader)
    elapsed = time.monotonic() - started

    if args.check_only:
        if args.json:
            payload = {
                "input": str(input_path),
                "output_dir": None,
                "check_only": True,
                "ld2": {
                    "version": reader.info.version_string,
                    "dict_id": reader.info.dict_id,
                    "dict_type": reader.info.dict_type,
                    "entries": reader.info.entry_count,
                    "deflate_streams": reader.info.stream_count,
                    "inflated_bytes": reader.info.total_inflated,
                },
                "encodings": {
                    "words": display_name(conversion.word_encoding),
                    "definitions": display_name(conversion.definition_encoding),
                },
                "counts": {
                    "entries": len(conversion.entries),
                    "skipped_empty_words": conversion.skipped_empty_words,
                    "empty_definitions": conversion.empty_definitions,
                    "duplicates_merged": 0,
                    "synonyms": 0,
                    "warnings": reporter.total,
                },
                "files": {"ifo": 0, "idx": 0, "dict": 0, "syn": 0},
                "elapsed_seconds": round(elapsed, 3),
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0

        if not args.quiet:
            print("Input:      {}".format(input_path.name))
            print(
                "LD2:        version {}, type {}, id {}".format(
                    reader.info.version_string,
                    reader.info.dict_type,
                    reader.info.dict_id,
                )
            )
            print("Entries:    {:,}".format(len(conversion.entries)))
            print(
                "Encodings:  words={}, definitions={}".format(
                    display_name(conversion.word_encoding),
                    display_name(conversion.definition_encoding),
                )
            )
            print("Output:     (check only, nothing written)")
            print("Warnings:   {:,}".format(reporter.total))
            print("Elapsed:    {:.2f} s".format(time.monotonic() - started))
        return 0

    if args.large_file and not args.quiet:
        print(
            "warning: StarDict 3.0.0 output may not load in older 32-bit readers",
            file=sys.stderr,
        )

    result = write_stardict(
        conversion.entries,
        output_dir,
        basename=basename,
        bookname=bookname,
        description=description,
        date=date,
        format=args.format,
        merge_duplicates=args.merge_duplicates,
        synonyms=args.synonyms,
        large_file=args.large_file,
        force=args.force,
    )

    files = _summary_files(result)

    if args.json:
        payload = {
            "input": str(input_path),
            "output_dir": str(output_dir),
            "check_only": False,
            "ld2": {
                "version": reader.info.version_string,
                "dict_id": reader.info.dict_id,
                "dict_type": reader.info.dict_type,
                "entries": reader.info.entry_count,
                "deflate_streams": reader.info.stream_count,
                "inflated_bytes": reader.info.total_inflated,
            },
            "encodings": {
                "words": display_name(conversion.word_encoding),
                "definitions": display_name(conversion.definition_encoding),
            },
            "counts": {
                "entries": result.wordcount,
                "skipped_empty_words": conversion.skipped_empty_words,
                "empty_definitions": conversion.empty_definitions,
                "duplicates_merged": result.duplicates_merged,
                "synonyms": result.synwordcount,
                "warnings": reporter.total,
            },
            "files": files,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if not args.quiet:
        print("Input:      {}".format(input_path.name))
        print(
            "LD2:        version {}, type {}, id {}".format(
                reader.info.version_string,
                reader.info.dict_type,
                reader.info.dict_id,
            )
        )
        print("Entries:    {:,}".format(result.wordcount))
        print(
            "Encodings:  words={}, definitions={}".format(
                display_name(conversion.word_encoding),
                display_name(conversion.definition_encoding),
            )
        )
        print("Output:     {}".format(output_dir))
        print(
            "Files:      .ifo ({:,} B), .idx ({:,} B), .dict ({:,} B)".format(
                files["ifo"], files["idx"], files["dict"]
            )
        )
        print("Warnings:   {:,}".format(reporter.total))
        print("Elapsed:    {:.2f} s".format(time.monotonic() - started))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    reporter = Reporter(quiet=args.quiet)
    started = time.monotonic()
    try:
        code = _run(args, reporter, started)
    except Ld2Error as exc:
        print("error: {}".format(exc), file=sys.stderr)
        if exc.hint:
            print("hint: {}".format(exc.hint), file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:
        return 130
    except Exception as exc:  # pragma: no cover - defensive
        if args.verbose:
            traceback.print_exc()
        print("internal error: {}".format(exc), file=sys.stderr)
        return 1
    reporter.finish()
    return code
