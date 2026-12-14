# Implementation Plan — Lingoes LD2 → StarDict Converter

| Field | Value |
|---|---|
| Source specification | [`.commandcode/spec/spec.md`](../spec/spec.md) |
| Status | Implemented and tested |
| Date | 2026-12-14 |
| Target | Python 3.9+ CLI, zero runtime dependencies |
| Reference input | `Romanized Japanese to Japanese and English Dictionary.ld2` |
| Primary output | StarDict 2.4.2: `.ifo`, `.idx`, `.dict` (text mode) |
| Optional output | `.syn`, StarDict 3.0.0 / 64-bit mode |

---

## 1. Purpose

This plan turns the format and behavior specification into an ordered,
testable implementation. Each phase produces a usable slice and has explicit
exit criteria. Format details live in the specification; this plan focuses on
what to build, in what order, and how to prove it works.

Implementation principle: **parse first, convert second, write third, polish
last.** Keep the LD2 parser independent from StarDict output so each can be
tested without the other.

---

## 2. Scope and constraints

### 2.1 In scope (v1)

- Parse normal Lingoes `.ld2` files (`dict_type == 3`), with best-effort
  support for the alternate-header variant (`dict_type != 3`).
- Detect headword and definition encodings independently:
  UTF-8, EUC-JP, UTF-16LE, UTF-16BE, with CLI overrides.
- Reconstruct definitions from the XML area and direct reference lists.
- Convert Lingoes/LDF markup to plain text.
- Write StarDict:
  - `.ifo` version `2.4.2`;
  - sorted `.idx`;
  - uncompressed `.dict` with `sametypesequence=m`;
  - optional `.syn` from `main|alt` headwords.
- Optional StarDict HTML output (`--format html`, conservative whitelist).
- Merge duplicate headwords by default.
- Atomic output directory handling.
- Human-readable and JSON summaries.
- Full unit/integration test suite, including the supplied Japanese sample
  and the Hebrew sample as a secondary regression.

### 2.2 Out of scope (v1)

- Dictzip `.dict.dz`, `.idx.gz`.
- `.ldx` support.
- Resource extraction (images/audio/video).
- Streaming/external sort for multi-million-entry dictionaries.
- GUI, web service, Windows packaging.

These are tracked in §12 and in the specification's future-work section.

### 2.3 Hard constraints

- No runtime third-party dependencies.
- Python 3.9+ (use `from __future__ import annotations`; prefer
  `Optional[...]`/`Union[...]` where runtime typing compatibility matters).
- Never emit a raw traceback for malformed input.
- Never leave a partially written output directory.
- Do not commit dictionary content or large binary fixtures.
- If implementation behavior differs from the spec, update the spec in the
  same change with a short rationale.

---

## 3. Deliverables

```text
lingoes-converter/
├── pyproject.toml
├── README.md
├── src/
│   └── ld2conv/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── errors.py
│       ├── ld2.py
│       ├── encodings.py
│       ├── markup.py
│       ├── convert.py
│       └── stardict.py
└── tests/
    ├── fixtures/
    │   ├── README.md
    │   └── ld2_builder.py
    ├── test_header.py
    ├── test_streams.py
    ├── test_records.py
    ├── test_encodings.py
    ├── test_markup.py
    ├── test_stardict.py
    ├── test_cli.py
    ├── test_reference_sample.py
    ├── test_readback.py
    └── test_fuzz.py
```

Optional, later: `tests/test_performance.py`, `src/ld2conv/dictzip.py`.

---

## 4. Work breakdown

Task sizes: **S** ≈ half day, **M** ≈ 1 day, **L** ≈ 2+ days.
Dependencies are listed explicitly; independent test tasks can proceed in
parallel with implementation.

### Phase 0 — Project scaffolding

| ID | Task | Depends on | Size | Exit criteria |
|---|---|---|---|---|
| P0-T1 | Create `pyproject.toml` with `src` layout, package name `ld2conv`, console script `ld2conv = "ld2conv.cli:main"`, `requires-python >= 3.9`. | — | S | `pip install -e .` succeeds. |
| P0-T2 | Create package skeleton: `__init__.py` (`__version__`), `__main__.py`, `errors.py`, empty `cli.py`. | P0-T1 | S | `python -m ld2conv --help` works. |
| P0-T3 | Add pytest config (`testpaths`, markers `reference`, `slow`), dev extra `pytest`, test directory tree. | P0-T1 | S | `pytest` collects zero tests without error. |
| P0-T4 | Add `README.md` stub with project purpose, spec link, and planned usage. | P0-T1 | S | README renders and links to spec. |
| P0-T5 | Add `.gitignore` for `__pycache__/`, `.pytest_cache/`, `*.egg-info/`, build artifacts, local output dirs. | P0-T1 | S | `git status` stays clean after a test run. |

**Phase 0 exit:** package installs, CLI help works, pytest runs.

---

### Phase 1 — LD2 parser and synthetic fixtures

This is the highest-risk phase. Implement the parser against the
specification's byte layout (§5) before touching conversion.

| ID | Task | Depends on | Size | Exit criteria |
|---|---|---|---|---|
| P1-T1 | `ld2.py`: safe little-endian helpers and `Ld2Info` dataclass. | P0 | S | Unit tests cover truncated slices and bounds. |
| P1-T2 | Parse file header (§5.2): magic, version, dict ID, `offset_data`; validate magic and bounds. | P1-T1 | S | Sample reports version `2.5`, ID `7f5f…5b4c`, `offset_data=0x15E0`. |
| P1-T3 | Parse summary block (§5.3): type, limit, `comp_header`, region lengths, permutation table span; implement `dict_type != 3` fallback (§5.11). | P1-T2 | M | Sample fields match the spec table. |
| P1-T4 | Parse compressed header and stream boundary table (§5.5); decompress zlib streams with size caps (§5.6). | P1-T3 | M | 369 streams, 6,045,339 inflated bytes; mismatch/corruption errors are clear. |
| P1-T5 | Parse 10-byte records and sentinel (§5.8); expose `iter_raw_entries()` with ref indexes, word bytes, XML bytes, flags. | P1-T4 | M | Sample reports 52,196 entries; sentinel validates. |
| P1-T6 | `tests/fixtures/ld2_builder.py`: build synthetic valid LD2 files with configurable entries, refs, encodings, streams and permutation. | P1-T1 | L | Builder output parses successfully; used by all parser tests. |
| P1-T7 | Tests `test_header.py`, `test_streams.py`, `test_records.py`: happy paths and corruption cases. | P1-T5, P1-T6 | M | All parser tests pass. |
| P1-T8 | Add `--check-only` plumbing that reports header/region/size/entry counts without writing output. | P1-T5, P4-T1 | S | Sample check prints the expected counts and creates no files. |

**Phase 1 exit:** from a clean checkout, a short script can open the sample,
report the spec's header values, and iterate all 52,196 raw entries without
error. Corruption tests fail cleanly with `Ld2FormatError`.

---

### Phase 2 — Encodings, headwords, references, markup

| ID | Task | Depends on | Size | Exit criteria |
|---|---|---|---|---|
| P2-T1 | `encodings.py`: BOM handling, candidate order (`UTF-8`, `EUC-JP`, `UTF-16LE`, `UTF-16BE`), sample collection, printability checks, overrides, strict full decode. | P1 | M | Japanese sample → UTF-8/UTF-8; Hebrew sample → UTF-16LE/UTF-8. |
| P2-T2 | Headword processing (§6.3): BOM/NUL/control cleanup, alternate-word split on `|`, 255-byte truncation, empty skip. | P2-T1 | S | Unit cases for ASCII, Japanese, Hebrew, `main\|alt`, overlong words. |
| P2-T3 | `markup.py`: text-mode Lingoes/LDF conversion (§6.4.1), including CDATA, `<H>` phonetics, `</F><F>` blocks, entities, controls, whitespace. | P2-T1 | L | Sample first entry → `アーバン, urban`; `chousho` becomes two lines. |
| P2-T4 | Reference reconstruction (§6.2): own definition first, direct refs in order, dedupe, skip self/out-of-range refs. | P2-T3 | S | Synthetic refs test passes; sample unaffected. |
| P2-T5 | Tests `test_encodings.py`, `test_markup.py`: Japanese, Hebrew, EUC-JP fixture, CDATA, tags, entities, empty/web pathological cases. | P2-T2..P2-T4 | M | All encoding/markup tests pass. |
| P2-T6 | Optional `ldf_to_html()` skeleton behind `--format html`; not required for v1 acceptance. | P2-T3 | M | Either implemented and tested, or explicitly returns "not implemented" with exit 2. |

**Phase 2 exit:** all 52,196 sample definitions decode and clean successfully;
spot checks match the spec. The Hebrew file proves per-region encoding
detection.

---

### Phase 3 — StarDict writer

| ID | Task | Depends on | Size | Exit criteria |
|---|---|---|---|---|
| P3-T1 | `stardict.py`: `stardict_key()` and stable sort; duplicate merge policy (§7.6). | P2 | S | Sort key matches `g_ascii_strcasecmp` + `strcmp`; duplicate tests pass. |
| P3-T2 | `.dict` writer: concatenate UTF-8 definitions, track offsets/sizes, enforce 4 GiB limit or 64-bit mode. | P3-T1 | M | Sample `.dict` is 3,046,270 bytes with contiguous slices. |
| P3-T3 | `.idx` writer: UTF-8 NUL word + big-endian offset/size; 32-bit and 64-bit modes. | P3-T2 | M | Sample `.idx` is 924,117 bytes; records resolve correctly. |
| P3-T4 | `.ifo` writer: magic, version, `wordcount`, `idxfilesize`, `bookname`, `description`, `date`, `sametypesequence`, optional `synwordcount`; fixed key order. | P3-T3 | S | `idxfilesize` and `wordcount` always match the files. |
| P3-T5 | `.syn` writer: alternate words from `|`, sorted with `stardict_key`, target index after merging; `--no-synonyms` drops alternatives. | P3-T3 | S | Synthetic `main\|alt` test produces correct `.syn`; sample has no `.syn`. |
| P3-T6 | Atomic output: temp dir inside parent, write, validate, then rename; `--force` backup/swap; cleanup on error. | P3-T2..T5 | M | Existing output refused without `--force`; interrupted run leaves no partial dir. |
| P3-T7 | Post-write readback validator: parse `.ifo`/`.idx`/`.dict`, check sort, bounds, contiguity, UTF-8, counts. | P3-T6 | M | Validator catches a deliberately corrupted output. |
| P3-T8 | Tests `test_stardict.py`, `test_readback.py`: layout, sorting, duplicates, synonyms, 32/64-bit, atomic behavior. | P3-T1..T7 | M | All writer tests pass. |

**Phase 3 exit:** a programmatic call writes a StarDict directory for the
sample with the expected sizes and passes readback.

---

### Phase 4 — CLI integration

| ID | Task | Depends on | Size | Exit criteria |
|---|---|---|---|---|
| P4-T1 | `cli.py`: argparse options from spec §9.2, size parser (`K/M/G`), defaults, help text, `--version`. | P0 | M | `--help` lists every option and default. |
| P4-T2 | Orchestration: parse → detect → convert → write; support `--check-only`, `--json`, `--quiet`, `-v/-vv`. | P1..P3 | M | Sample runs end-to-end with default options. |
| P4-T3 | Reporter/warning counter: summary, first-20-per-kind warnings, `... (N more)`, JSON counts. | P4-T2 | S | Warning cap and JSON schema verified. |
| P4-T4 | Error handling and exit codes: map `Ld2FormatError`, `UnsupportedLd2Error`, `EncodingError`, `OutputError`, unexpected errors, SIGINT. | P4-T2 | S | No tracebacks for expected failures; codes match spec §9.5. |
| P4-T5 | Tests `test_cli.py`: default output path, overrides, `--force`, `--check-only`, JSON, bad encodings, bad output dir. | P4-T1..T4 | M | All CLI tests pass. |

**Phase 4 exit:** the binary/console script converts the sample end-to-end;
`--check-only` writes nothing; malformed files produce clean errors.

---

### Phase 5 — Acceptance, performance, documentation

| ID | Task | Depends on | Size | Exit criteria |
|---|---|---|---|---|
| P5-T1 | `test_reference_sample.py`: Japanese acceptance table, spot checks, expected sizes, reproducible date. | P4 | M | All reference assertions pass or skip if sample absent. |
| P5-T2 | Hebrew regression in the same or separate test: encoding pair, counts, sizes. | P4 | S | Hebrew expectations pass when the file is present. |
| P5-T3 | Performance smoke test: sample under 10 s, peak memory reasonable; record measured numbers in README or test output. | P4 | S | No accidental quadratic behavior. |
| P5-T4 | Fuzz/corruption cases: truncations, bad offsets, bad zlib, oversized lengths, invalid refs; assert no hang/traceback/partial output. | P3, P4 | M | All cases exit 2/3/4 with actionable messages. |
| P5-T5 | README: install, usage, examples, limitations, output layout, compatibility notes, legal note about sample dictionaries. | P4 | S | A new user can convert a file from the README alone. |
| P5-T6 | Final spec-vs-implementation audit; update spec if any deliberate deviation was made. | All | S | No undocumented behavior. |
| P5-T7 | Optional real-reader check with `sdcv` or GoldenDict if installed; otherwise document readback validation. | P4 | S | Result recorded in README or PR notes. |

**Phase 5 exit:** `pytest` green, reference acceptance green, README complete,
no known critical defects.

---

### Phase 6 — Optional follow-ups (not v1)

| Feature | Trigger | Notes |
|---|---|---|
| HTML output (`h`) | Implemented; revisit for link/image coverage | Strict tag whitelist; use `<br>`, not `<br/>`. |
| Dictzip `.dict.dz` | Output-size or StarDict-recommendation concern | Implement DICT `RA` extra field with stdlib zlib; test with `dictzip -t`. |
| `.idx.gz` | Large index files | `idxfilesize` still records uncompressed size. |
| `.syn` from refs | Reference semantics confirmed | Only when refs clearly mean alternate words. |
| Streaming/external sort | >1M entries or memory cap | SQLite or chunked merge sort. |
| `.ldx` | Separate parser work | Reuse container/streams; different index semantics. |
| Metadata extraction | Reliable LD2 field found | Use only with validation; filename remains fallback. |

---

## 5. File-by-file implementation checklist

### 5.1 `src/ld2conv/ld2.py`

- [x] `_u16(buf, off)`, `_u32(buf, off)` with explicit bounds errors.
- [x] `Ld2Info` dataclass matching spec §10.2.
- [x] `read_info(path) -> Ld2Info`.
- [x] `_parse_info`, `_read_stream_table`.
- [x] `_inflate` with `zlib.decompressobj` and `max_length`.
- [x] `Ld2File` (or `Ld2Reader`) holding `data`, `inflated`, `info`, and
  the derived section offsets.
- [x] `iter_raw_entries()` yielding `RawEntry`.
- [x] Sentinel validation and per-entry range validation.
- [x] Permutation table validation (warn only).
- [x] Flag counting for diagnostics.
- [x] Clear errors with offset/stream/entry context.

### 5.2 `src/ld2conv/encodings.py`

- [x] `CANDIDATES = ("utf-8", "euc-jp", "utf-16-le", "utf-16-be")`.
- [x] `detect_encoding(chunks, override, *, max_entries=500, max_bytes=1 MiB)`.
- [x] BOM handling and stripping.
- [x] `is_plausible_text(text)` (controls, surrogates, private use, U+FFFD).
- [x] `decode_strict(data, encoding, *, label, index)`.
- [x] `codecs.lookup` validation for user overrides.
- [x] No silent `errors="ignore"`.

### 5.3 `src/ld2conv/markup.py`

- [x] Compiled module-level regexes.
- [x] `ldf_to_text(fragment: bytes, encoding: str) -> str`.
- [x] CDATA extraction.
- [x] `<img>` removal, `</F><F>` newline, `<br>`/`<n />` newline.
- [x] `<H />` removal; `<H>…</H>` → `[inner] `.
- [x] `<ref>`/`<Y>` inner-text handling.
- [x] HTML unescape after tag removal.
- [x] Control-character and whitespace normalization.
- [x] Optional `ldf_to_html()` behind a separate function (`--format html`).
- [ ] Tag-count collection for `-vv` diagnostics (optional).

### 5.3a `src/ld2conv/convert.py`

- [x] Collect raw entries once and index them by source index for references.
- [x] Detect word/definition encodings independently.
- [x] Apply `--normalize` before markup conversion.
- [x] Clean headwords, split `main|alt`, enforce the 255-byte limit.
- [x] Convert own fragment plus direct references, deduplicated.
- [x] Count skipped words, empty definitions, truncations.
- [x] Return a `ConversionResult` with entries and statistics.

### 5.4 `src/ld2conv/stardict.py`

- [x] `stardict_key(word: str) -> tuple[bytes, bytes]`.
- [x] `_merge_sorted(entries)` duplicate merge.
- [x] `write_stardict(entries, output_dir, *, bookname, description, date,
  format, merge_duplicates, synonyms, large_file) -> WriteResult`.
- [x] `.dict` first, tracking offsets; then `.idx`; then `.syn`; then `.ifo`.
- [x] `idxfilesize` computed from actual bytes.
- [x] Temp directory + `os.replace` + `--force` backup swap.
- [x] `validate_stardict(...)` readback.
- [x] 64-bit mode (`version=3.0.0`, `idxoffsetbits=64`).
- [x] `WriteResult` with file sizes/counts for the CLI summary.

### 5.5 `src/ld2conv/cli.py`

- [x] `build_parser()`.
- [x] `parse_size("2G")`.
- [x] `main(argv=None) -> int`.
- [x] Default output dir/basename/bookname.
- [x] `--check-only` path that never touches the output directory.
- [x] `--json` schema as in spec §9.4.
- [x] Reporter and warning cap.
- [x] Exit code mapping.
- [x] SIGINT cleanup and exit 130.

### 5.6 `src/ld2conv/errors.py`

- [x] `Ld2Error`, `Ld2FormatError`, `UnsupportedLd2Error`, `EncodingError`,
  `OutputError`.
- [x] Optional `hint` attribute for actionable messages.

### 5.7 Tests

- [x] `ld2_builder.py` builds valid files with one or more streams, refs,
  flags, encodings, permutation, sentinel.
- [x] Parser corruption cases.
- [x] Encoding and markup unit cases.
- [x] Writer layout and readback.
- [x] CLI behavior and exit codes.
- [x] Reference sample acceptance.
- [x] Optional fuzz/performance.

---

## 6. Interface contracts

Keep these stable; tests and the CLI depend on them.

```python
@dataclass(frozen=True)
class Ld2Info:
    path: Path
    file_size: int
    version: tuple[int, int]
    dict_id: str  # lowercase hex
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
    flags_counts: dict[int, int]

@dataclass(frozen=True)
class RawEntry:
    index: int
    flags: int
    ref_indexes: tuple[int, ...]
    word_bytes: bytes
    xml_bytes: bytes

@dataclass
class Entry:
    headword: str
    definition: str
    synonyms: list[str]
    source_index: int

@dataclass(frozen=True)
class WriteResult:
    output_dir: Path
    ifo_path: Path
    idx_path: Path
    dict_path: Path
    syn_path: Path | None
    wordcount: int
    synwordcount: int
    idx_size: int
    dict_size: int
```

Function signatures:

```python
def read_info(path: Path) -> Ld2Info: ...
def iter_raw_entries(path: Path, info: Ld2Info | None = None) -> Iterator[RawEntry]: ...
def detect_encoding(chunks: Iterable[bytes], override: str | None = None) -> str: ...
def ldf_to_text(fragment: bytes, encoding: str) -> str: ...
def write_stardict(entries: Iterable[Entry], output_dir: Path, **options) -> WriteResult: ...
```

If targeting Python 3.9 strictly, replace `X | None` with `Optional[X]` or add
`from __future__ import annotations` consistently.

---

## 7. Test plan

### 7.1 Unit test matrix

| Area | Test file | Required cases |
|---|---|---|
| Header | `test_header.py` | sample values; wrong magic; short file; bad `offset_data`; version formatting |
| Streams | `test_streams.py` | 1/2/many streams; boundary mismatch; truncated zlib; inflated-size mismatch; decompression cap |
| Records | `test_records.py` | sentinel; next-record end offsets; refs; invalid refs; flags; out-of-range ranges |
| Encodings | `test_encodings.py` | Japanese UTF-8; Hebrew UTF-16LE/UTF-8; EUC-JP synthetic; ASCII; invalid bytes; BOM; override |
| Markup | `test_markup.py` | empty `<H />`; phonetic `<H><L>…</L></H>`; multi-`<F>`; CDATA; entities; `<ref>`/`<Y>`; unknown tags; controls; whitespace |
| StarDict | `test_stardict.py` | sort key; idx layout; offsets; ifo; duplicate merge; syn; 32/64-bit; atomic output |
| Readback | `test_readback.py` | independent parse of every entry; sort; bounds; UTF-8; counts |
| CLI | `test_cli.py` | defaults; overrides; `--check-only`; `--force`; JSON; encoding failure; exit codes |
| Reference | `test_reference_sample.py` | Japanese acceptance table and spot checks; Hebrew regression |
| Robustness | `test_fuzz.py` (optional) | truncations/mutations; no hang/traceback/partial output |

### 7.2 Synthetic fixture builder

`tests/fixtures/ld2_builder.py` must construct a complete file without
external data:

```python
build_ld2(
    path,
    entries=[("word", "<C><F><H /><I><N>definition</N></I></F></C>")],
    *,
    version=(2, 5),
    dict_type=3,
    word_encoding="utf-8",
    xml_encoding="utf-8",
    streams=2,
    flags=None,
    refs=None,
    permutation="identity",
) -> Path
```

The builder must write:

1. 0x60-byte header with magic, version, ID, and `offset_data`;
2. summary block with type/limits/lengths/permutation;
3. compressed header with total size, block size, reserved, stream table;
4. zlib streams;
5. inflated index records including sentinel;
6. word area with optional ref lists;
7. XML area;
8. valid `limit` and stream boundaries.

It should also expose helpers to corrupt a field (offset, length, boundary,
magic) so negative tests do not hand-edit bytes.

### 7.3 Reference sample acceptance (exact)

Input:
`/home/hiepnguyen2/Downloads/lingoes/Romanized Japanese to Japanese and English Dictionary.ld2`

Command:

```bash
python -m ld2conv \
  "/home/hiepnguyen2/Downloads/lingoes/Romanized Japanese to Japanese and English Dictionary.ld2" \
  -o /tmp/ld2out \
  --basename romanized-japanese \
  --date 2026.12.14
```

Expected:

| Check | Expected |
|---|---|
| Entries | `52,196` |
| Streams | `369` |
| Inflated bytes | `6,045,339` |
| Word encoding | `UTF-8` |
| Definition encoding | `UTF-8` |
| `wordcount` | `52,196` |
| `.idx` size | `924,117` |
| `.dict` size | `3,046,270` |
| `.syn` | absent |
| Empty definitions | `0` |
| First headword | `a-ban` → `アーバン, urban` |
| Multi-sense check | `chousho` → two lines with `:01` |
| Last headword | `zuuzuushii` |

### 7.4 Hebrew regression

Input:
`/home/hiepnguyen2/Downloads/lingoes/Vicon Hebrew-English Dictionary.ld2`

Expected:

| Check | Expected |
|---|---|
| Entries | `87,588` |
| Streams | `613` |
| Inflated bytes | `10,036,036` |
| Word encoding | `UTF-16LE` |
| Definition encoding | `UTF-8` |
| `.idx` size | `2,307,549` |
| `.dict` size | `3,320,114` |
| Empty definitions | `0` |

This test is the guard against accidentally using one global encoding.

### 7.5 Reproducibility

```bash
SOURCE_DATE_EPOCH=1734134400 python -m ld2conv "$SAMPLE" -o /tmp/a
SOURCE_DATE_EPOCH=1734134400 python -m ld2conv "$SAMPLE" -o /tmp/b
diff -r /tmp/a /tmp/b
```

Expected: no differences. `.ifo` date must be `2024.12.14`.

### 7.6 CLI/error matrix

| Scenario | Expected |
|---|---|
| Valid sample | exit 0, summary, files written |
| `--check-only` | exit 0, counts, no output directory |
| Missing input | exit 2, message, no traceback |
| Wrong magic | exit 2 |
| Corrupt stream | exit 2 with stream index/offset |
| Unknown encoding override | exit 3 with codec name |
| Undecodable bytes | exit 3 with entry index |
| Output exists, no `--force` | exit 4 |
| `--force` with existing output | exit 0, previous files replaced |
| Keyboard interrupt | exit 130, temp dir cleaned |
| `--json` | valid JSON on stdout, warnings on stderr |

### 7.7 Real-reader smoke test (optional)

If available:

```bash
sdcv -l -d /tmp/ld2out
sdcv -d /tmp/ld2out a-ban
```

Or load the output directory in GoldenDict and query `a-ban`, `chousho`,
`zuuzuushii`. Record the result. If no reader is installed, rely on
`test_readback.py`.

---

## 8. Verification commands

```bash
SAMPLE="/home/hiepnguyen2/Downloads/lingoes/Romanized Japanese to Japanese and English Dictionary.ld2"
SAMPLE_HE="/home/hiepnguyen2/Downloads/lingoes/Vicon Hebrew-English Dictionary.ld2"

# Install (choose one)
python -m pip install -e ".[dev]"
# or, if uv is available:
uv pip install -e ".[dev]"

# Static checks / tests
pytest -q
pytest -q -m reference
ruff check src tests        # optional, if ruff is added

# Manual parse check
python -m ld2conv "$SAMPLE" --check-only -v

# End-to-end (Japanese and Hebrew)
python -m ld2conv "$SAMPLE" -o /tmp/ld2out --date 2026.12.14
python -m ld2conv "$SAMPLE_HE" -o /tmp/ld2out-he --date 2026.12.14

# Verify output (independent readback)
pytest -q tests/test_readback.py

# JSON summary
python -m ld2conv "$SAMPLE" --check-only --json | python -m json.tool
```

The implementation is not complete until the exact acceptance numbers in
§7.3 and the reproducibility check in §7.5 pass.

---

## 9. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| LD2 variants (`dict_type != 3`, alternate headers) are not covered by samples | Medium | Implement the documented fallback; validate bounds; warn and fail clearly; keep parser layered. |
| Encoding false positives, especially UTF-16LE accepting arbitrary even bytes | High | Candidate order, BOM handling, printability checks, per-region detection, explicit overrides, Hebrew regression. |
| Markup rules are ambiguous or sample-specific | Medium | Follow spec §6.4 exactly; keep unknown tags transparent; golden spot checks; make rules table-driven. |
| Exact `.dict` size changes when whitespace rules change | Low | Acceptance test documents the expected size; update deliberately with spec change. |
| Large dictionaries exhaust memory | Medium | Enforce `--max-inflated-size`; clear error; document streaming as future work. |
| StarDict compatibility differences | Medium | Conservative output (`m`, 2.4.2, contiguous `.dict`, sorted `.idx`); readback validator; optional sdcv/GoldenDict check. |
| Partial output on crash/interrupt | High | Temp dir in same parent; fsync; rename; backup/swap for `--force`; cleanup in `finally`. |
| Path traversal / weird filenames | Medium | Sanitize basename; reject separators/`..`; write only under `--output-dir`. |
| Malicious zlib/offset values | High | Bounds checks before slicing; decompression caps; entry-count cap; no XML parser. |
| Python 3.9 typing incompatibilities | Low | `from __future__ import annotations`; prefer `Optional`/`Union`; run tests on the minimum version. |
| Reproducibility drift from date/locale | Low | `SOURCE_DATE_EPOCH`; explicit byte sort; fixed `.ifo` key order. |
| Copyright of dictionary content | High | Do not commit samples or generated definitions; tests use environment paths and skip when absent. |

---

## 10. Suggested commit sequence

Keep each commit independently reviewable and green.

1. `chore: scaffold ld2conv package and CLI skeleton`
2. `feat: parse LD2 header, summary and compressed streams`
3. `feat: parse LD2 index records and raw entries`
4. `test: add synthetic LD2 fixture builder and parser tests`
5. `feat: detect encodings and clean headwords`
6. `feat: convert Lingoes markup to plain text`
7. `feat: reconstruct referenced definitions`
8. `feat: write StarDict ifo/idx/dict`
9. `feat: add synonym and duplicate handling`
10. `feat: atomic output and readback validation`
11. `feat: end-to-end CLI with check-only and JSON`
12. `test: reference sample and Hebrew regression acceptance`
13. `test: corruption and CLI error matrix`
14. `docs: README, usage and limitations`
15. `chore: final cleanup and spec alignment`

If a commit needs a format decision that is not in the spec, update the spec
first or in the same commit.

---

## 11. Definition of done

- [x] `pip install -e ".[dev]"` succeeds on Python 3.9+ (verified on 3.12; syntax targets 3.9).
- [x] `python -m ld2conv --help` documents all spec §9.2 options.
- [x] `pytest -q` passes.
- [x] Reference Japanese acceptance passes with exact counts/sizes/spot checks.
- [x] Hebrew regression confirms per-region encoding detection.
- [x] `--check-only` writes nothing.
- [x] Output passes independent readback validation.
- [x] Malformed inputs exit 2/3 with actionable messages and no traceback.
- [x] Existing output requires `--force`; interrupted runs leave no partial dir.
- [x] No runtime third-party dependencies.
- [x] README covers install, usage, output layout, limits, and legal note.
- [x] No dictionary content or large binaries are committed.
- [x] Any deliberate spec deviation is documented in `spec.md`.

---

## 12. Open items and defaults

All v1 behavior is locked by the specification. The only deferred decisions
are explicitly optional:

| Item | v1 default | Revisit when |
|---|---|---|
| HTML definitions | Implemented (`--format html`, conservative whitelist) | Link or image handling needs to change |
| `.dict.dz` | Plain `.dict` | Output size or StarDict recommendation becomes important |
| `.idx.gz` | Plain `.idx` | Large index or startup performance |
| `.syn` from refs | Disabled | Reference semantics are confirmed |
| Streaming sort | In-memory | Dictionaries exceed memory limits |
| `.ldx` | Unsupported | Separate feature request |
| Metadata from LD2 | Filename stem | A reliable field is reverse-engineered |

---

## Appendix A — Task dependency graph

```text
P0 scaffolding
   │
   ▼
P1 parser ──────► P1 fixture/tests
   │
   ▼
P2 encodings ──► P2 markup ──► P2 refs/tests
   │
   ▼
P3 sort/merge ─► P3 dict/idx/ifo/syn ─► P3 atomic/readback/tests
   │
   ▼
P4 CLI ────────► P4 CLI tests
   │
   ▼
P5 reference/performance/fuzz/docs
   │
   ▼
v1 complete
```

## Appendix B — Reference values quick sheet

| Value | Japanese sample | Hebrew sample |
|---|---:|---:|
| File size | 1,965,600 | 2,720,296 |
| LD2 version | 2.5 | 2.0 |
| Dictionary type | 3 | 3 |
| Entries | 52,196 | 87,588 |
| Streams | 369 | 613 |
| Inflated index | 521,970 | 875,890 |
| Inflated words | 454,353 | 1,590,348 |
| Inflated XML | 5,069,016 | 7,569,798 |
| Total inflated | 6,045,339 | 10,036,036 |
| Word encoding | UTF-8 | UTF-16LE |
| Definition encoding | UTF-8 | UTF-8 |
| Output `.idx` | 924,117 | 2,307,549 |
| Output `.dict` | 3,046,270 | 3,320,114 |
