# Lingoes LD2 → StarDict Converter — Specification

| Field | Value |
|---|---|
| Status | Draft v1.0 |
| Date | 2026-12-14 |
| Target | Python 3.9+ command-line converter |
| Input | Lingoes `.ld2` dictionary (binary container) |
| Output | StarDict dictionary directory (`.ifo`, `.idx`, `.dict`, optional `.syn`) |
| Reference input | `/home/hiepnguyen2/Downloads/lingoes/Romanized Japanese to Japanese and English Dictionary.ld2` |

## Table of contents

- [1. Summary](#1-summary)
- [2. Goals and non-goals](#2-goals-and-non-goals)
  - [2.1 Goals](#21-goals)
  - [2.2 Non-goals (v1)](#22-non-goals-v1)
- [3. References](#3-references)
  - [3.1 Official Lingoes source format (semantics)](#31-official-lingoes-source-format-semantics)
  - [3.2 Reverse-engineered LD2 layout](#32-reverse-engineered-ld2-layout)
  - [3.3 StarDict file format](#33-stardict-file-format)
- [4. Conventions](#4-conventions)
- [5. Input format: Lingoes LD2](#5-input-format-lingoes-ld2)
  - [5.1 High-level layout](#51-high-level-layout)
  - [5.2 File header](#52-file-header)
  - [5.3 Summary block](#53-summary-block)
  - [5.4 Permutation table](#54-permutation-table)
  - [5.5 Compressed-data header and stream table](#55-compressed-data-header-and-stream-table)
  - [5.6 Decompression](#56-decompression)
  - [5.7 Inflated section layout](#57-inflated-section-layout)
  - [5.8 Index records (10 bytes each)](#58-index-records-10-bytes-each)
  - [5.9 Words and reference lists](#59-words-and-reference-lists)
  - [5.10 Validation summary](#510-validation-summary)
  - [5.11 Other dictionary type (`dict_type != 3`)](#511-other-dictionary-type-dict_type--3)
  - [5.12 Sample facts (Japanese reference file)](#512-sample-facts-japanese-reference-file)
- [6. From raw entries to logical entries](#6-from-raw-entries-to-logical-entries)
  - [6.1 Encoding detection](#61-encoding-detection)
  - [6.2 Reconstructing definitions and references](#62-reconstructing-definitions-and-references)
  - [6.3 Headwords](#63-headwords)
  - [6.4 Markup conversion](#64-markup-conversion)
  - [6.5 Empty and pathological entries](#65-empty-and-pathological-entries)
  - [6.6 Source dictionary metadata](#66-source-dictionary-metadata)
- [7. Output format: StarDict](#7-output-format-stardict)
  - [7.1 Files and naming](#71-files-and-naming)
  - [7.2 `.ifo` file](#72-ifo-file)
  - [7.3 `.idx` file](#73-idx-file)
  - [7.4 `.dict` file](#74-dict-file)
  - [7.5 `.syn` file (optional)](#75-syn-file-optional)
  - [7.6 Duplicate headwords](#76-duplicate-headwords)
  - [7.7 Large files (optional)](#77-large-files-optional)
  - [7.8 Compatibility profile](#78-compatibility-profile)
- [8. Conversion pipeline](#8-conversion-pipeline)
  - [8.1 End-to-end pseudocode](#81-end-to-end-pseudocode)
  - [8.2 Determinism](#82-determinism)
  - [8.3 Validation after writing](#83-validation-after-writing)
- [9. Command-line interface](#9-command-line-interface)
  - [9.1 Synopsis](#91-synopsis)
  - [9.2 Options](#92-options)
  - [9.3 Examples](#93-examples)
  - [9.4 Human-readable output](#94-human-readable-output)
  - [9.5 Exit codes](#95-exit-codes)
- [10. Architecture](#10-architecture)
  - [10.1 Package layout](#101-package-layout)
  - [10.2 Core data types](#102-core-data-types)
  - [10.3 Public API](#103-public-api)
  - [10.4 Error hierarchy](#104-error-hierarchy)
- [11. Error handling and diagnostics](#11-error-handling-and-diagnostics)
  - [11.1 Structural errors](#111-structural-errors)
  - [11.2 Per-entry warnings](#112-per-entry-warnings)
  - [11.3 Logging levels](#113-logging-levels)
- [12. Performance and resources](#12-performance-and-resources)
- [13. Security and robustness](#13-security-and-robustness)
- [14. Testing and acceptance](#14-testing-and-acceptance)
  - [14.1 Unit tests](#141-unit-tests)
  - [14.2 Synthetic fixtures](#142-synthetic-fixtures)
  - [14.3 Reference sample acceptance (Japanese)](#143-reference-sample-acceptance-japanese)
  - [14.4 Additional regression sample (Hebrew)](#144-additional-regression-sample-hebrew)
  - [14.5 Reproducibility test](#145-reproducibility-test)
  - [14.6 Compatibility test](#146-compatibility-test)
  - [14.7 Fuzz / corruption tests](#147-fuzz--corruption-tests)
- [15. Edge cases](#15-edge-cases)
- [16. Future work](#16-future-work)
- [17. Decisions locked for v1](#17-decisions-locked-for-v1)
- [Appendix A — Sample header dump (Japanese)](#appendix-a--sample-header-dump-japanese)
- [Appendix B — Reference entry walk-through](#appendix-b--reference-entry-walk-through)
- [Appendix C — Lingoes/LDF markup quick reference](#appendix-c--lingoesldf-markup-quick-reference)

---

## 1. Summary

Build a small, dependency-free Python tool that reads a Lingoes `.ld2`
dictionary and writes a standards-compliant StarDict dictionary that can be
loaded by StarDict, GoldenDict, sdcv, KOReader and similar readers.

The binary LD2 container is not officially documented. This specification
defines the exact layout used by the reference implementations, verified
against the supplied sample dictionary, and then defines the conversion and
StarDict output rules precisely enough to implement and test.

The first release (v1) targets:

- correct decoding of the sample Japanese dictionary;
- plain-text definitions (`sametypesequence=m`);
- uncompressed `.dict` (valid StarDict; no third-party tools);
- deterministic output;
- a clear CLI and a test suite.

HTML definitions, dictzip compression, and `.ldx` support are explicitly
deferred (see §16).

---

## 2. Goals and non-goals

### 2.1 Goals

1. Read an `.ld2` file without Lingoes or Windows.
2. Correctly parse the LD2 header, compressed streams, index records, word
   area and definition area.
3. Detect the word and definition encodings independently and allow manual
   overrides.
4. Convert Lingoes/LDF markup to readable plain text, or optionally to a
   conservative HTML subset.
5. Write a valid, sorted StarDict dictionary.
6. Produce useful diagnostics for unsupported or corrupt files instead of
   crashing with a traceback.
7. Be testable on the supplied sample and on small synthetic fixtures.

### 2.2 Non-goals (v1)

- `.ldx` (other Lingoes dictionary container).
- Compiling `.ldf` source files into `.ld2`.
- Extracting images, audio, video or other resources.
- Decrypting or interpreting the opaque regions of the LD2 header.
- Reproducing Lingoes' exact styling.
- A GUI or a web service.
- Editing or re-writing `.ld2` files.
- Shipping copyrighted dictionary content in the repository.

---

## 3. References

### 3.1 Official Lingoes source format (semantics)

<http://www.lingoes.net/en/dictionary/dict_format.php>

This page documents the `.ldf` source format, not the binary `.ld2` container.
It is authoritative for:

- dictionary metadata lines (`###Title`, `###Description`, ...);
- alternate words written as `main|alt1|alt2`;
- definition markup: `<b>`, `<i>`, `<u>`, `<sup>`, `<sub>`, `<br/>`,
  `<font color="#RRGGBB">`, `<ref>`;
- entities: `&lt;`, `&gt;`, `&amp;`.

The compiled `.ld2` keeps the same semantics and stores definitions in a
container-specific markup, which is mapped in §6.4.

### 3.2 Reverse-engineered LD2 layout

The layout in §5 is derived from these independent implementations and
verified byte-for-byte against both supplied sample files:

- `nviet/lingoes-converter` (PHP):
  <https://github.com/nviet/lingoes-converter>
- `librehat/kdictionary-lingoes` (C++/Qt):
  <https://github.com/librehat/kdictionary-lingoes>
- `PurlingNayuki/lingoes-extractor` (Java, original by Xiaoyun Zhu):
  <https://github.com/PurlingNayuki/lingoes-extractor>
- `medre22932-png/ld2-to-apple-dictionary` (Python):
  <https://github.com/medre22932-png/ld2-to-apple-dictionary>

These are references only. The implementation must be original code, with its
own tests and error handling.

### 3.3 StarDict file format

StarDict's official format description (mirrored):

<https://github.com/ilius/pyglossary/blob/master/doc/stardict/spec.md>

Key points used here:

- magic line `StarDict's dict ifo file`;
- version `2.4.2` (32-bit offsets) or `3.0.0` with `idxoffsetbits=64`;
- `.idx` sorted with `stardict_strcmp()`;
- `sametypesequence=m` means each `.dict` entry is UTF-8 text with no type
  byte and no trailing NUL;
- optional `.syn` maps synonyms to `.idx` positions.

---

## 4. Conventions

- All multi-byte integers in the LD2 container are **little-endian** unless
  explicitly stated otherwise.
- All multi-byte integers in StarDict files are **big-endian / network byte
  order**.
- `u8`, `u16`, `u32`, `u64` mean unsigned integers of that width.
- `file[a:b]` is a byte slice, end-exclusive.
- "record" means a 10-byte LD2 index record (§5.8).
- "entry" means a logical dictionary entry: headword + definition.
- "stream" means one zlib stream inside the LD2 compressed-data section.
- RFC 2119 terms: **MUST**, **SHOULD**, **MAY**.

The sample is 1,965,600 bytes. Its key values are used throughout as concrete
examples.

---

## 5. Input format: Lingoes LD2

### 5.1 High-level layout

```
+--------------------------- 0x00
| File header (0x60 bytes)  |
+--------------------------- 0x60
| Opaque prelude            |  (high-entropy; ignored)
+--------------------------- offset_data
| Summary block             |
|  - type and offsets       |
|  - inflated section sizes |
|  - permutation table      |
+--------------------------- offset_index + 4*N
| Compressed-data header    |
|  - total inflated size    |
|  - block size             |
|  - stream boundary table  |
+--------------------------- data_start
| zlib stream 0             |
| zlib stream 1             |
| ...                       |
+--------------------------- limit
| Trailing byte(s)          |  (ignored)
+--------------------------- EOF
```

The inflated data produced by the zlib streams is one contiguous byte string:

```
+--------------------------- 0
| 10-byte index records     |  inflated_index_len
+--------------------------- inflated_words_index_len
| Words + reference lists   |  inflated_words_len
+--------------------------- inflated_words_index_len + inflated_words_len
| Definition XML fragments  |  inflated_xml_len
+--------------------------- total inflated size
```

### 5.2 File header

The first `0x60` bytes are fixed-size. Known fields:

| Offset | Size | Type | Meaning | Sample |
|---:|---:|---|---|---|
| `0x00` | 4 | bytes | Magic `?LD2` | `3F 4C 44 32` |
| `0x04` | 16 | bytes | Opaque key/hash | — |
| `0x14` | 4 | bytes | Observed constant `4321` (ASCII) | `34 33 32 31` |
| `0x18` | 2 | u16 | Dictionary major version | `2` |
| `0x1A` | 2 | u16 | Dictionary minor version | `5` |
| `0x1C` | 16 | bytes | Dictionary ID / fingerprint | `7f5f…5b4c` |
| `0x2C` | 4 | u32 | Observed constant `1` | `1` |
| `0x30` | 4 | u32 | Observed constant `177` | `177` |
| `0x34` | 16 | bytes | Opaque key/hash | — |
| `0x44` | 20 | bytes | Zero padding | all zero |
| `0x58` | 4 | u32 | Observed constant `1` | `1` |
| `0x5C` | 4 | u32 | Relative offset to summary block | `0x1580` |

Compute:

```
offset_data = u32(file[0x5C:0x60]) + 0x60
```

For the sample: `0x1580 + 0x60 = 0x15E0`.

Rules:

- Reject a file whose first 4 bytes are not `?LD2`. If they are `?LDX`,
  report "LDX is not supported".
- `offset_data` MUST satisfy `0x60 <= offset_data < file_size`.
- `file[0x60:offset_data]` is opaque. Do **not** try to decrypt or parse it.
- The version fields are informational. A major version other than 2 SHOULD
  produce a warning, not an automatic failure.

### 5.3 Summary block

Let `base = offset_data` for the normal case (`dict_type == 3`), or the
alternate base described in §5.12 otherwise.

| Offset | Size | Type | Meaning |
|---:|---:|---|---|
| `+0x00` | 4 | u32 | Dictionary type (`3` = normal dictionary) |
| `+0x04` | 4 | u32 | End offset, relative to `base + 8` |
| `+0x08` | 4 | u32 | Compressed-header offset, relative to `base + 0x1C` |
| `+0x0C` | 4 | u32 | Inflated index-record area length |
| `+0x10` | 4 | u32 | Inflated word-area length |
| `+0x14` | 4 | u32 | Inflated XML-area length |
| `+0x18` | 4 | u32 | Compressed section size (`limit - comp_header`) |
| `+0x1C` | `4*N` | u32[] | Permutation table (§5.4) |

Compute:

```
dict_type     = u32(base + 0x00)
limit         = u32(base + 0x04) + base + 8
offset_index  = base + 0x1C
comp_header   = u32(base + 0x08) + offset_index
index_len     = u32(base + 0x0C)
words_len     = u32(base + 0x10)
xml_len       = u32(base + 0x14)
comp_size     = u32(base + 0x18)
```

For the sample:

| Field | Value |
|---|---:|
| `base` | `0x15E0` |
| `dict_type` | `3` |
| `limit` | `0x1DFE1F` (file size − 1) |
| `offset_index` | `0x15FC` |
| `comp_header` | `0x3458C` |
| `index_len` | `521,970` |
| `words_len` | `454,353` |
| `xml_len` | `5,069,016` |
| `comp_size` | `1,751,187` |
| permutation count `N` | `52,196` |

Validation:

- `limit <= file_size`, `limit > comp_header`.
- `comp_size == limit - comp_header` (warn if not).
- `index_len % 10 == 0`.
- `index_len > 0`, `words_len > 0`, `xml_len > 0`.
- `limit` may be `file_size - 1`; trailing bytes are ignored.

### 5.4 Permutation table

The table contains `N = (comp_header - offset_index) // 4` little-endian u32
values. In both supplied samples it is a permutation of `0 .. N-1`:

- Japanese sample: identity (`0, 1, 2, ...`);
- Hebrew sample: a non-identity permutation.

The exact purpose is unknown (likely an index/order table). The converter:

- MUST use `N` only to locate `comp_header`;
- MUST NOT depend on the table contents for entry order;
- MAY validate that it is a permutation and log a warning otherwise;
- MUST NOT fail solely because the table is not a permutation.

Also note `N` normally equals the entry count (`index_len/10 - 1`), but this
should not be assumed; validate and warn if they differ.

### 5.5 Compressed-data header and stream table

At `comp_header`:

| Offset | Size | Type | Meaning | Sample |
|---:|---:|---|---|---:|
| `+0x00` | 4 | u32 | Total inflated size | `6,045,339` |
| `+0x04` | 4 | u32 | Block size (informational) | `16,384` |
| `+0x08` | 4 | u32 | Reserved (`0`) | `0` |
| `+0x0C` | `4*S` | u32[] | Stream end boundaries | `S = 369` |

The stream table is variable-length and has no explicit count. Read it as
follows:

```
p = comp_header + 12
boundaries = []
loop:
    v = u32(file[p:p+4]); p += 4
    boundaries.append(v)
    if p + v >= limit:
        break
data_start = p
```

Requirements:

- `boundaries` MUST be strictly increasing positive values.
- The final value MUST satisfy `data_start + boundaries[-1] == limit`
  exactly. If it is greater than `limit`, or smaller, the stream table cannot
  be trusted: abort with a clear error. (The sample has exact equality; do
  not guess where a malformed table ends.)
- `data_start` is the start of the first zlib stream.
- `S = len(boundaries)`; for the sample `S = 369`.
- `u32(comp_header)` MUST equal the sum of the inflated stream sizes.
- `u32(comp_header)` MUST equal `index_len + words_len + xml_len`.

The first stream spans `[data_start, data_start + boundaries[0])`; stream `i`
spans `[data_start + boundaries[i-1], data_start + boundaries[i])`.

### 5.6 Decompression

Each stream is a **zlib** stream (RFC 1950), not gzip and not raw deflate.
Use `zlib.decompress` or `zlib.decompressobj`.

For the sample:

- 369 streams;
- first compressed stream length `6,849` bytes;
- last boundary `1,749,699`;
- total compressed span `1,749,699` bytes;
- inflated size `6,045,339` bytes for a 1,965,600-byte file.

Rules:

- Decompress streams in order and concatenate the output.
- Verify the concatenated length equals `u32(comp_header)`.
- On failure, report the stream index and absolute file offset.
- Guard against decompression bombs: allocate no more than the declared total
  size plus a small tolerance, and enforce `--max-inflated-size` (default
  2 GiB).

### 5.7 Inflated section layout

Let `inflated` be the concatenated output.

```
offset_defs  = 0
offset_words = index_len
offset_xml   = index_len + words_len
total        = index_len + words_len + xml_len
```

- `inflated[0:index_len]` — 10-byte index records.
- `inflated[offset_words:offset_xml]` — word bytes and reference lists.
- `inflated[offset_xml:total]` — definition XML fragments.

For the sample:

| Region | Start | Length |
|---|---:|---:|
| Index records | `0` | `521,970` |
| Words | `521,970` | `454,353` |
| Definitions | `976,323` | `5,069,016` |
| Total | — | `6,045,339` |

### 5.8 Index records (10 bytes each)

There are `records = index_len // 10` records. The first `entry_count =
records - 1` are dictionary entries; the last is a sentinel.

Each record is:

| Offset | Size | Type | Meaning |
|---:|---:|---|---|
| `+0` | 4 | u32 | Start of ref-list/word in the word area |
| `+4` | 4 | u32 | Start of definition XML fragment |
| `+8` | 1 | u8 | Flags (meaning unknown; preserve for diagnostics) |
| `+9` | 1 | u8 | Number of reference-list entries |

**Important:** the record does *not* store its own end offsets. The end offsets
of record `i` are the start offsets of record `i+1`:

```
word_start = u32(rec_i[0:4])
xml_start  = u32(rec_i[4:8])
flags      = rec_i[8]
ref_count  = rec_i[9]

word_end   = u32(rec_{i+1}[0:4])
xml_end    = u32(rec_{i+1}[4:8])
```

This is why the sentinel exists. The sentinel's `word_start` MUST equal
`words_len` and its `xml_start` MUST equal `xml_len`. Do not read the
sentinel's own "end" fields; they would spill into the word area.

For entry `i`, the byte ranges are:

```
ref_bytes  = inflated[offset_words + word_start : offset_words + word_start + 4*ref_count]
word_bytes = inflated[offset_words + word_start + 4*ref_count : offset_words + word_end]
xml_bytes  = inflated[offset_xml + xml_start : offset_xml + xml_end]
```

Validation for every entry:

- `0 <= word_start <= word_end <= words_len`
- `0 <= xml_start <= xml_end <= xml_len`
- `word_start + 4*ref_count <= word_end`
- `ref_count` is at most 255 by construction; also enforce a sane maximum
  (e.g. 1,000) to catch corruption.
- Every reference index is `< entry_count`; skip invalid references with a
  warning.
- A reference to the entry itself is ignored with a warning.
- Do not recursively expand references (see §6.2).

### 5.9 Words and reference lists

The word area is a packed byte blob. For an entry:

- `ref_count` little-endian `u32` values occupy the first `4*ref_count` bytes
  of the entry's word range;
- the headword bytes follow immediately;
- the next entry starts at `word_end`, which may include another ref list.

For the sample every `ref_count` is `0`, so `word_bytes` is exactly
`inflated[offset_words + word_start : offset_words + word_end]`.

Flags distribution in the sample: `51,917` entries with `flags=0`, `279` with
`flags=1`. The flag does not appear to affect decoding. Preserve it in debug
output and ignore it for conversion.

### 5.10 Validation summary

A conforming parser MUST check:

1. magic and header bounds;
2. summary offsets and lengths;
3. `index_len % 10 == 0` and `entry_count > 0`;
4. sentinel start offsets equal `words_len` / `xml_len`;
5. stream boundaries are monotonic and end exactly at `limit`;
6. inflated size equals the declared total and the sum of the three regions;
7. per-entry ranges and reference indexes;
8. decoded strings are valid in the chosen encodings.

A single malformed entry SHOULD NOT abort the whole conversion if the ranges
are still valid: log a warning and skip it. Structural corruption (bad header,
bad streams, failed sentinel) MUST abort.

### 5.11 Other dictionary type (`dict_type != 3`)

The supplied samples both use `dict_type == 3`, which means the summary block
is at `offset_data`. Some LD2 variants store a second header:

```
alternate = u32(base + 0x04) + base + 12
```

If `dict_type != 3` and `alternate + 0x1C <= file_size`, use
`base = alternate` and parse the same summary fields. Otherwise report
"This file does not contain a readable dictionary" and exit with code 2.

Implementations SHOULD treat this branch as best-effort and report the
detected dictionary type in diagnostics.

### 5.12 Sample facts (Japanese reference file)

| Property | Value |
|---|---|
| File size | `1,965,600` bytes |
| Magic | `?LD2` |
| Version | `2.5` |
| Dictionary ID | `7f5f6a3e6ede684a9e7935fb04825b4c` |
| Dictionary type | `3` |
| `offset_data` | `0x15E0` |
| Entries | `52,196` |
| Index records | `52,197` (includes sentinel) |
| Permutation table | `52,196` values, identity |
| Deflate streams | `369` |
| Inflated index length | `521,970` |
| Inflated words length | `454,353` |
| Inflated XML length | `5,069,016` |
| Total inflated | `6,045,339` |
| Word encoding | `UTF-8` |
| Definition encoding | `UTF-8` |
| Entries with `ref_count > 0` | `0` |
| Entries with `flags == 1` | `279` |
| CDATA fragments | `0` |
| `<img>` tags | `0` |

Observed definition tags in this sample: `C`, `F`, `H`, `I`, `N`.
Example raw fragment:

```xml
<C><F><H /><I><N>アーバン, urban</N></I></F></C>
```

---

## 6. From raw entries to logical entries

### 6.1 Encoding detection

Word bytes and definition XML bytes are encoded independently. Detect each
separately.

Candidates, in order:

1. `UTF-8`
2. `EUC-JP`
3. `UTF-16LE`
4. `UTF-16BE`

Algorithm:

1. If the user supplied `--word-encoding` / `--definition-encoding`, use that
   Python codec and skip detection.
2. If the sample begins with a BOM (`EF BB BF`, `FF FE`, `FE FF`), select the
   corresponding codec, strip the BOM, and stop.
3. Build a sample of up to 500 entries or 1 MiB, whichever comes first, from
   the region being detected (words or XML).
4. For each candidate, decode strictly. Reject a candidate if decoding fails
   or the result contains:
   - C0 control characters other than `\t`, `\r`, `\n`;
   - surrogate code points (`Cs`);
   - private-use code points (`Co`) in more than 1% of characters;
   - U+FFFD.
5. The first candidate that passes wins.
6. Decode the full region strictly with the chosen codec. If a later entry
   fails, abort with the entry index and byte offset.
7. If no candidate passes, exit with code 3 and tell the user to pass an
   explicit encoding.

Notes:

- ASCII-only data will usually be detected as UTF-8, which is correct.
- The Hebrew sample uses `UTF-16LE` words and `UTF-8` XML. Detection MUST
  therefore be per-region; a single global encoding is wrong.
- Do not use `errors="ignore"` by default. Silent data loss is unacceptable.
- Optional `--normalize {none,NFC,NFKC}` (default `none`) applies Unicode
  normalization after decoding, before markup processing.

### 6.2 Reconstructing definitions and references

For entry `i`:

1. Decode its own XML fragment `xml_bytes`.
2. Convert the fragment to text/HTML (`§6.4`).
3. If `ref_count > 0`, read the referenced indexes in order. For each valid
   reference `r` (`r != i`, `r < entry_count`), decode and convert record
   `r`'s XML fragment. Do not follow references of `r`.
4. Join non-empty parts in this order: own part first, then references in
   listed order. Use `\n` as the separator; drop exact duplicate parts.
5. If the result is empty, log a warning and write an empty definition.

There is no recursion and no cycle risk. The reference readers prepend or
append referenced fragments; this specification chooses the deterministic
order "own, then refs" because it is easier to reason about. The sample has
no references, so this choice does not affect the reference output.

### 6.3 Headwords

Decode `word_bytes` with the word encoding, then:

1. Strip a leading U+FEFF BOM if present.
2. Remove NUL characters.
3. Replace `\r`, `\n`, `\t` with a single space; collapse runs of ASCII
   spaces/tabs to one space.
4. Trim Unicode whitespace.
5. If the result is empty, skip the entry with a warning.
6. If the headword contains `|`, split it into alternate words
   (`main|alt1|alt2`). The first non-empty part is the displayed headword;
   the others become synonyms (§7.5).
7. Encode the headword as UTF-8. If it exceeds 255 bytes, truncate at a
   UTF-8 code-point boundary to <= 255 bytes and log a warning. StarDict
   requires `strlen(word) < 256`.
8. Do not change case, punctuation, or spacing beyond the above.
9. Do not apply NFC/NFKC unless `--normalize` was requested.

### 6.4 Markup conversion

The XML fragments are not well-formed XML documents (multiple roots,
container tags, sometimes CDATA). Do not use `ElementTree` or an XML parser.
Use a tolerant, deterministic tag-level transformation.

#### 6.4.1 Text mode (default, `sametypesequence=m`)

Processing order for each fragment:

1. If the fragment contains `<![CDATA[`, extract the content between the
   first `<![CDATA[` and the first following `]]>` and use only that content.
2. Otherwise, apply these transformations in order:
   - remove `<img ...>` tags entirely;
   - replace a closing `</F>` followed by an opening `<F ...>` with `\n`;
   - replace a closing `</I>` followed by an opening `<I ...>` with `\n`
     (this separates sibling senses inside one `<F>` block);
   - replace `<n />`, `<n/>`, `<br>`, `<br/>` with `\n`;
   - remove empty `<H ... />` tags;
   - replace `<H ...>inner</H>` with `[inner] `, where tags inside `inner`
     are stripped and whitespace is trimmed; if `inner` is empty, remove it;
   - replace `<ref ...>inner</ref>` and `<Y ...>inner</Y>` with `inner`;
   - remove all remaining `<...>` tags, keeping their text content.
3. Unescape HTML entities with `html.unescape` (after tag removal, so
   `&lt;` becomes a literal `<` in the text).
4. Remove C0 control characters except `\n` and `\t`; remove U+FFFE/U+FFFF.
5. Normalize `\r\n` and `\r` to `\n`; replace `\t` with a space; replace
   U+00A0 (NBSP) with a space; collapse runs of spaces/form-feed/vertical-tab
   to one space.
6. Strip each line, drop empty lines, join with `\n`, and trim the result.

This maps the sample fragment:

```xml
<C><F><H /><I><N>アーバン, urban</N></I></F></C>
```

to:

```text
アーバン, urban
```

and a multi-sense fragment:

```xml
<C><F><H /><I><N>調書 [ちょうしょ], protocol, preliminary memo</N></I></F>
   <F><H /><I><N>:01\t長所 [ちょうしょ], strong point</N></I></F></C>
```

to:

```text
調書 [ちょうしょ], protocol, preliminary memo
:01 長所 [ちょうしょ], strong point
```

Reference-behavior notes:

- The leading `:01` and any tab are preserved as literal text; they are part
  of the source data. Do not invent dictionary-specific cleanup.
- `<H>` with content is turned into a bracketed phonetic prefix. Empty
  `<H />` is common in the sample and produces nothing.
- Unknown tags are stripped but their text remains. This preserves content
  even for Lingoes versions whose container tags are not in the table below.

#### 6.4.2 Tag mapping table

| Lingoes / LDF tag | Text mode | HTML mode (optional) |
|---|---|---|
| `<C>`, `</C>` | remove | remove |
| `<F>`, `</F>` | block boundary → `\n` | `<br>` |
| `<I>`, `</I>` | remove (sibling `<I>` blocks → `\n`) | remove (sibling blocks → `<br>`) |
| `<N>`, `</N>` | remove | remove |
| `<H />` | remove | remove |
| `<H>…</H>` | `[inner] ` | `<span class="phonetic">[inner]</span>` |
| `<L>…</L>` | inner text | inner text |
| `<U>…</U>` | inner text | `<font color="#c00000">…</font>` |
| `<M>…</M>` | inner text | `<font color="#009900">…</font>` |
| `<g>…</g>` | inner text | `<b>…</b>` |
| `<h>…</h>` | inner text | `<i>…</i>` |
| `<b>`, `<i>`, `<u>`, `<sup>`, `<sub>` | inner text | preserve |
| `<font color="…">` | inner text | preserve |
| `<ref>…</ref>` | inner text | `<a href="bword://…">…</a>` |
| `<Y O="target">label</Y>` | `label` | `<a href="bword://target">label</a>` |
| `<n />`, `<br/>`, `<br>` | `\n` | `<br>` (not `<br/>`) |
| `<img …>` | remove | remove |
| `<ï>`, `</ï>` | list item separator | `<br>• ` |
| `<Ô>`, `</Ô>`, `<Ã>`, `<Å>`, `<Í>` | inner text | inner text |
| unknown tags | inner text | inner text |

HTML mode is optional in v1. If implemented, it MUST emit only the tags
StarDict's built-in HTML renderer understands: `b`, `big`, `i`, `s`, `sub`,
`sup`, `small`, `tt`, `u`, `font`, `br`, `hr`, `a`, `img`. Strip event
handlers, scripts, styles and unknown attributes. Do not pass through raw
HTML from the source.

### 6.5 Empty and pathological entries

- Empty headword after trimming: skip, increment `skipped_empty_words`.
- Empty definition: keep the entry with a zero-length definition, log a
  warning, increment `empty_definitions`. (The sample has none.)
- Definition larger than a fixed cap (1 MiB per entry): keep the first 1 MiB
  at a UTF-8 boundary and warn. Failing instead of truncating is not part of
  v1.
- Headword longer than 255 bytes: truncate at a code-point boundary and warn.
- Duplicate headword: see §7.6.
- A `<ref>` link that points to a missing target: the link text is kept as
  plain text; no `.syn` entry is generated from it.

### 6.6 Source dictionary metadata

LD2 does not expose a reliable title in the parsed sections. Use the input
filename stem as `bookname`. Optionally parse `--bookname` to override.
The version and dictionary ID are included in the StarDict description for
traceability.

---

## 7. Output format: StarDict

### 7.1 Files and naming

Write a directory containing:

```
<basename>.ifo
<basename>.idx
<basename>.dict          (or <basename>.dict.dz in a future version)
<basename>.syn           (only when synonyms exist)
```

Defaults:

- `basename` = sanitized input filename stem;
- output directory = `<input parent>/<input stem>.stardict/`;
- both may be overridden with `--basename` and `--output-dir`.

Sanitize `basename`:

- replace `/`, `\`, NUL and C0 controls with `_`;
- trim leading/trailing dots and spaces;
- if empty, use `dictionary`;
- do not lowercase, do not transliterate, do not strip Unicode.

The directory name and `bookname` may contain spaces and non-ASCII text.

### 7.2 `.ifo` file

UTF-8, LF line endings, one final newline. Required key order (the order is
not semantically significant, but fixed for reproducibility):

```ini
StarDict's dict ifo file
version=2.4.2
wordcount=52196
idxfilesize=924117
bookname=Romanized Japanese to Japanese and English Dictionary
description=Converted from Lingoes LD2 (version 2.5, id 7f5f6a3e6ede684a9e7935fb04825b4c)
date=2026.12.14
sametypesequence=m
```

Rules:

- Magic line: exactly `StarDict's dict ifo file`.
- `version=2.4.2` for 32-bit offsets. Use `3.0.0` plus
  `idxoffsetbits=64` only when `--large-file` is set.
- `wordcount` = number of records in `.idx` after duplicate merging.
- `idxfilesize` = exact byte size of the uncompressed `.idx` file.
- `bookname` = input stem or `--bookname`; no newlines.
- `description` = one line; replace newlines with `<br>`. Include source
  filename, LD2 version, and dictionary ID.
- `date` = `YYYY.MM.DD`, from `--date`, else `SOURCE_DATE_EPOCH`, else the
  current local date.
- `sametypesequence=m` in text mode; `h` in HTML mode.
- `synwordcount=<n>` MUST be present if and only if a `.syn` file is written.
- Do not write empty optional keys.

### 7.3 `.idx` file

Binary, big-endian. For each entry, in sorted order:

```
word_str              UTF-8, NUL-terminated
word_data_offset      u32 big-endian (or u64 if idxoffsetbits=64)
word_data_size        u32 big-endian
```

Rules:

- `word_str` MUST be < 256 bytes and MUST NOT contain NUL.
- `word_data_offset` is the byte offset of the definition in `.dict`.
- `word_data_size` is the byte length of the definition in `.dict`.
- Offsets MUST be non-decreasing and definitions MUST be contiguous:
  `offset[i] + size[i] == offset[i+1]` and the last entry ends at the
  `.dict` size. The writer MAY reuse an offset for identical definitions,
  but v1 writes contiguous data.
- Sorting MUST use StarDict's comparison, not Python's default locale sort:

```
stardict_strcmp(a, b):
    folded_a = ASCII-lowercase(a)
    folded_b = ASCII-lowercase(b)
    if folded_a != folded_b:
        return bytewise_compare(folded_a, folded_b)
    return bytewise_compare(a, b)
```

where "ASCII-lowercase" maps bytes `0x41..0x5A` to `0x61..0x7A` and leaves
all other bytes unchanged. Compare the UTF-8 byte sequences.

In Python:

```python
def stardict_key(word: str) -> tuple[bytes, bytes]:
    b = word.encode("utf-8")
    folded = bytes(c + 32 if 0x41 <= c <= 0x5A else c for c in b)
    return folded, b
```

- Duplicate headwords are allowed by StarDict 2.4.8+, but v1 merges them by
  default (see §7.6).
- Write the exact number of entries reflected by `wordcount`.

### 7.4 `.dict` file

Pure concatenation of definition bytes, in `.idx` order.

Because `sametypesequence=m` (or `h`) is used:

- do NOT write a type byte;
- do NOT write a length prefix;
- do NOT write a trailing NUL;
- each entry's bytes are exactly the UTF-8 text/HTML of its definition.

The `.idx` offset and size determine the boundaries.

For the reference sample with default text mode:

| File | Size |
|---|---:|
| `.idx` | `924,117` bytes |
| `.dict` | `3,046,270` bytes |

The `.idx` size can be derived independently:

```
sum(len(headword_utf8)) + wordcount*1 + wordcount*8
= 454,353 + 52,196 + 417,568
= 924,117
```

### 7.5 `.syn` file (optional)

Write only if synonyms were produced (`main|alt` in a headword) and
`--synonyms` is enabled (default on).

Format, sorted by synonym using `stardict_strcmp`:

```
synonym_word       UTF-8, NUL-terminated
original_word_index u32 big-endian  (position in .idx, 0-based)
```

Rules:

- `synonym_word` MUST be < 256 bytes.
- If a synonym exceeds 255 UTF-8 bytes, truncate at a code-point boundary and
  log a warning; skip it if the truncated result is empty.
- Skip a synonym identical to the main headword.
- If the same synonym maps to the same target more than once, write it once.
- If the same synonym maps to different targets, write both records (StarDict
  allows this).
- `synwordcount` in `.ifo` equals the number of records.
- Synonyms are not counted in `wordcount`.
- References (`ref_count`) do NOT automatically become synonyms in v1.
- With `--no-synonyms`, alternate words after `|` are discarded; the main
  headword is still written. This is a lossy but explicit choice.

### 7.6 Duplicate headwords

Default: merge duplicates.

- Group entries by exact normalized headword string.
- Concatenate their definitions in source order, separated by `\n`, and drop
  exact duplicate fragments.
- The merged entry occupies one `.idx` slot.
- Choose the first source occurrence for diagnostics.
- `wordcount` counts merged entries.
- `--no-merge-duplicates` writes separate `.idx` records instead; this is
  valid for StarDict 2.4.8+ but is not the default.

The reference sample has zero duplicate headwords, so merging has no effect.

### 7.7 Large files (optional)

Default `version=2.4.2`, 32-bit offsets and sizes.

If `--large-file` is set:

- `version=3.0.0`
- `idxoffsetbits=64`
- `.idx` offset field is u64 big-endian; size remains u32 big-endian.
- `.dict` may exceed 4 GiB.
- Print a warning that 32-bit StarDict builds may not load the result.

Without `--large-file`, fail with a clear error if any offset or the final
`.dict` size exceeds `0xFFFFFFFF`, and suggest `--large-file`.

### 7.8 Compatibility profile

The default output is intentionally conservative:

- version `2.4.2`;
- one text meaning type (`m`);
- no resources;
- UTF-8 everywhere;
- sorted index;
- contiguous definitions;
- no `.idx.gz`, no `.dict.dz`, no `.oft`, no `.clt`.

This is accepted by StarDict 2.4.2+, GoldenDict, sdcv, KOReader and most
other readers.

---

## 8. Conversion pipeline

### 8.1 End-to-end pseudocode

```text
parse CLI arguments
validate input path and encoding overrides
open input, parse header (§5.2)
compute summary offsets (§5.3)
parse compressed header and stream table (§5.5)
decompress all streams and verify size (§5.6)
validate sentinel and regions (§5.7–5.9)
detect word/definition encodings (§6.1)

entries = []
for i in 0 .. entry_count-1:
    raw = read_record(i)
    headword = normalize_headword(decode(raw.word_bytes))
    if headword is empty: warn; continue
    main, synonyms = split_alternates(headword)
    definition = clean(own_xml, refs...)  # §6.2, §6.4
    entries.append((main, definition, synonyms, i, raw.flags))

sort entries by stardict_key(main)
merge duplicates if enabled
assign .idx indexes
write .dict while tracking offsets and sizes
write .idx with big-endian offset/size
if synonyms: write .syn
compute idxfilesize, wordcount, synwordcount
write .ifo
validate output by re-reading .idx/.dict
atomically move temp output into place
print summary
```

### 8.2 Determinism

Given the same input, options, and date, two runs MUST produce byte-identical
`.ifo`, `.idx`, `.dict` and `.syn` files.

- Sort is stable and uses an explicit byte key, never locale collation.
- Timestamps are not embedded except through the `date` field.
- `SOURCE_DATE_EPOCH` (Unix seconds) overrides the current date, for
  reproducible builds.
- Output key order in `.ifo` is fixed.

### 8.3 Validation after writing

Before publishing the output, the converter SHOULD re-open the generated
`.idx` and `.dict` and check:

- `wordcount` matches the record count;
- `idxfilesize` matches the actual `.idx` size;
- every offset/size is in bounds;
- entries are sorted according to `stardict_key`;
- every definition is valid UTF-8;
- `.dict` has no gaps or overlaps;
- `.ifo` parses as key/value pairs with the required keys.

If validation fails, delete the temporary output and exit non-zero. Never
leave a half-written dictionary in the target directory.

---

## 9. Command-line interface

### 9.1 Synopsis

```text
ld2conv INPUT.ld2 [options]
python -m ld2conv INPUT.ld2 [options]
```

### 9.2 Options

| Option | Default | Description |
|---|---|---|
| `-o, --output-dir DIR` | `<input parent>/<input stem>.stardict` | Output directory |
| `--basename PREFIX` | sanitized input stem | Output file prefix |
| `--bookname NAME` | input stem | StarDict `bookname` |
| `--format {text,html}` | `text` | Definition format and `sametypesequence` |
| `--word-encoding ENC` | auto | Python codec for headwords |
| `--definition-encoding ENC` | auto | Python codec for definitions |
| `--normalize {none,NFC,NFKC}` | `none` | Unicode normalization |
| `--merge-duplicates` | on | Merge identical headwords |
| `--no-merge-duplicates` | — | Keep duplicates as separate entries |
| `--synonyms` | on | Write `.syn` when `main\|alt` is found |
| `--no-synonyms` | — | Do not write `.syn` |
| `--max-word-bytes N` | `255` | Truncate longer headwords |
| `--max-inflated-size SIZE` | `2G` | Refuse larger inflated data |
| `--large-file` | off | Use StarDict 3.0.0 with 64-bit offsets |
| `--date YYYY.MM.DD` | today / `SOURCE_DATE_EPOCH` | `.ifo` date |
| `--description TEXT` | generated | Override `.ifo` description |
| `--force` | off | Replace an existing output directory |
| `--check-only` | off | Parse and report, write nothing |
| `--json` | off | Print a JSON summary to stdout |
| `-q, --quiet` | off | Only errors |
| `-v, --verbose` | off | Detailed progress and diagnostics |
| `--version` | — | Print version and exit |
| `-h, --help` | — | Show help and exit |

`SIZE` accepts `K`, `M`, `G` suffixes (binary units).

### 9.3 Examples

```bash
# Default: writes ./Romanized Japanese ...stardict/
ld2conv "Romanized Japanese to Japanese and English Dictionary.ld2"

# Explicit output and metadata
ld2conv input.ld2 \
  -o out/ \
  --basename romanized-japanese \
  --bookname "Romanized Japanese"

# Parse and print counts only
ld2conv input.ld2 --check-only --verbose

# Force encodings (bypass auto-detection)
ld2conv input.ld2 --word-encoding utf-16-le --definition-encoding utf-8

# Large dictionary
ld2conv big.ld2 --large-file
```

### 9.4 Human-readable output

On success, print a short summary:

```text
Input:      Romanized Japanese to Japanese and English Dictionary.ld2
LD2:        version 2.5, type 3, id 7f5f6a3e6ede684a9e7935fb04825b4c
Entries:    52,196
Encodings:  words=UTF-8, definitions=UTF-8
Output:     ./Romanized Japanese ...stardict/
Files:      .ifo (262 B), .idx (924,117 B), .dict (3,046,270 B)
Warnings:   0
Elapsed:    1.9 s
```

With `--json`, print a single JSON object:

```json
{
  "input": "...ld2",
  "output_dir": "...",
  "ld2": {
    "version": "2.5",
    "dict_id": "7f5f...",
    "dict_type": 3,
    "entries": 52196,
    "deflate_streams": 369,
    "inflated_bytes": 6045339
  },
  "encodings": {"words": "utf-8", "definitions": "utf-8"},
  "counts": {
    "entries": 52196,
    "skipped_empty_words": 0,
    "empty_definitions": 0,
    "duplicates_merged": 0,
    "synonyms": 0,
    "warnings": 0
  },
  "files": {
    "ifo": 262, "idx": 924117, "dict": 3046270, "syn": 0
  },
  "elapsed_seconds": 1.92
}
```

### 9.5 Exit codes

| Code | Meaning |
|---:|---|
| `0` | Success (warnings allowed) |
| `1` | Unexpected internal error |
| `2` | Invalid or unsupported LD2 input |
| `3` | Encoding detection or strict decoding failure |
| `4` | Output exists, permission denied, or I/O error |
| `130` | Interrupted (Ctrl-C) |

Errors MUST go to stderr and MUST include the failing offset, stream, or
entry index when applicable.

---

## 10. Architecture

### 10.1 Package layout

```text
lingoes-converter/
├── pyproject.toml
├── README.md
├── src/
│   └── ld2conv/
│       ├── __init__.py        # __version__
│       ├── __main__.py        # python -m ld2conv
│       ├── cli.py             # argparse, orchestration, summaries
│       ├── errors.py          # exception hierarchy
│       ├── ld2.py             # header, streams, records, raw entries
│       ├── encodings.py       # detection and strict decoding
│       ├── markup.py          # LDF/Lingoes markup -> text/HTML
│       ├── convert.py         # raw entries -> logical entries
│       └── stardict.py        # writer, sort key, validation
└── tests/
    ├── fixtures/
    │   ├── README.md
    │   └── ld2_builder.py     # synthetic LD2 builder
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

No runtime third-party dependencies. `pytest` is a development dependency
only.

### 10.2 Core data types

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
```

### 10.3 Public API

```python
def read_info(path: Path) -> Ld2Info: ...
def iter_raw_entries(path: Path, info: Ld2Info | None = None) -> Iterator[RawEntry]: ...
def detect_encoding(chunks: Iterable[bytes], override: str | None = None) -> str: ...
def ldf_to_text(fragment: bytes, encoding: str) -> str: ...
def ldf_to_html(fragment: bytes, encoding: str) -> str: ...  # optional
def build_entries(reader: Ld2File, *, format: str = "text", ...) -> ConversionResult: ...
def write_stardict(entries: Iterable[Entry], output_dir: Path, *, ...) -> WriteResult: ...
```

`iter_raw_entries` should read the file once and decompress once. It may keep
the inflated buffer and word/xml offsets in memory for the duration of the
iteration. The sample is small enough for this; see §12.

### 10.4 Error hierarchy

```text
Ld2Error
├── Ld2FormatError        # structural corruption (exit 2)
├── UnsupportedLd2Error   # LDX, unknown type, too large (exit 2)
├── EncodingError         # detection/decode failure (exit 3)
└── OutputError           # existing output, I/O, validation (exit 4)
```

`cli.py` catches these, prints a one-line message plus an optional hint, and
returns the corresponding exit code. Unexpected exceptions are logged with
`-v` and return 1.

---

## 11. Error handling and diagnostics

### 11.1 Structural errors

Abort immediately on:

- wrong magic;
- `offset_data` outside the file;
- `limit` outside the file or before `comp_header`;
- non-monotonic or out-of-range stream boundaries;
- final stream boundary not equal to `limit`;
- inflated-size mismatch;
- `index_len % 10 != 0`;
- sentinel offsets not equal to `words_len` / `xml_len`;
- an entry range outside its region (this may alternatively be a warning if
  the rest of the file is usable; the default is to warn and skip that entry).

The error message MUST include the relevant offset/value, for example:

```text
error: stream 12 ends at 0x123456, past limit 0x120000
error: sentinel word start 0x6EE01 != words length 0x6EE00
```

### 11.2 Per-entry warnings

Warn and continue for:

- invalid reference index;
- self-reference;
- empty headword (skip);
- empty definition (keep);
- headword truncation;
- definition truncation;
- duplicate headword merged;
- invalid UTF-8 only when `--lossy` is explicitly enabled (not in v1).

Limit repeated warnings to avoid flooding: print the first 20 of each kind,
then a final `... (N more)` line.

### 11.3 Logging levels

- default: summary + warnings;
- `-v`: header fields, stream count/sizes, encoding samples, tag counts,
  first/last entry, output validation;
- `-vv`: per-stream offsets, flag distribution, sample raw fragments;
- `-q`: errors only;
- `--json`: machine-readable summary on stdout; warnings still on stderr.

---

## 12. Performance and resources

Reference implementation prototype on the sample (pure Python, single run):

- wall time ≈ 2 s;
- peak RSS ≈ 52 MB;
- inflated data ≈ 6 MB;
- output ≈ 4 MB.

Requirements:

- Sample conversion SHOULD complete in under 10 s on a modern laptop.
- Peak memory SHOULD stay below 8× the inflated size plus the output entries.
- Avoid quadratic string concatenation; use lists and `b"".join`.
- Compile all regular expressions once at module import.
- Write `.dict` incrementally, but keep the entry list in memory for sorting.
- `--check-only` MUST NOT write output and SHOULD avoid building the full
  `.dict`/`.idx` buffers.
- For dictionaries too large to hold in memory, v1 may fail with a clear
  message; external sorting / SQLite spilling is future work (§16).

---

## 13. Security and robustness

Treat the `.ld2` file as untrusted input.

- Validate every offset and length before slicing; never let Python raise
  `IndexError` for a malformed file.
- Do not trust the declared inflated size blindly: cap decompression with
  `zlib.decompressobj().decompress(data, max_length=remaining)` and fail if
  output exceeds the declared size.
- Enforce `--max-inflated-size` (default 2 GiB) and a maximum entry count
  (default 10 million).
- Do not use `eval`, `pickle`, `exec`, or an XML parser with external entity
  support.
- In HTML mode, strip `<script>`, `<style>`, event-handler attributes, and
  `javascript:` URLs. Emit only known tags/attributes.
- Sanitize output paths: reject `..`, absolute `--basename`, and path
  separators; write only inside `--output-dir`.
- Do not follow symlinks when replacing the output directory.
- Do not overwrite unrelated files: the converter owns only
  `<basename>.ifo/.idx/.dict/.dict.dz/.syn` inside the output directory.

---

## 14. Testing and acceptance

### 14.1 Unit tests

1. **Header**
   - valid sample header values;
   - wrong magic;
   - `offset_data` out of range;
   - version formatting (`2.5`, `2.0`).
2. **Compressed streams**
   - one stream, multiple streams;
   - boundary monotonicity;
   - truncated stream;
   - inflated-size mismatch;
   - decompression-bomb cap.
3. **Records**
   - sentinel handling;
   - next-record end offsets;
   - non-zero `ref_count`;
   - invalid reference indexes;
   - flags preserved.
4. **Encodings**
   - UTF-8 Japanese sample;
   - UTF-16LE Hebrew words + UTF-8 definitions;
   - synthetic EUC-JP;
   - ASCII-only data;
   - invalid bytes -> exit 3.
5. **Markup**
   - empty `<H />`;
   - `<H><L>…</L></H>` phonetic;
   - multi-`<F>` -> newlines;
   - CDATA;
   - `&amp;`, `&lt;`, `&gt;`;
   - `<ref>` and `<Y>`;
   - unknown tags;
   - control-character removal;
   - idempotence of whitespace cleanup.
6. **StarDict writer**
   - sort key matches `stardict_strcmp` for case/ASCII/Unicode;
   - `.idx` byte layout;
   - contiguous offsets and sizes;
   - `.ifo` required keys and `idxfilesize`;
   - duplicate merging;
   - `.syn` sorting and `synwordcount`;
   - 64-bit mode.
7. **CLI**
   - default output path;
   - `--check-only`;
   - existing output without/with `--force`;
   - `--json` schema;
   - exit codes.
8. **Readback validation**
   - an independent test reader parses the generated files and reconstructs
     every entry.

### 14.2 Synthetic fixtures

`tests/fixtures/ld2_builder.py` builds minimal valid LD2 files in memory or
on disk. It must support:

- header fields (version, ID, type);
- one or more zlib streams;
- index records with refs;
- word encoding variants;
- XML fragments with CDATA, images, tags;
- sentinel generation;
- a permutation table (identity and non-identity).

This keeps unit tests independent of large copyrighted dictionaries.

### 14.3 Reference sample acceptance (Japanese)

Input:
`/home/hiepnguyen2/Downloads/lingoes/Romanized Japanese to Japanese and English Dictionary.ld2`

Configuration: default options, `--date 2026.12.14`,
`--no-synonyms` (sample has no `|`), text mode.

| Check | Expected |
|---|---|
| Parse succeeds | yes |
| Version | `2.5` |
| Dictionary ID | `7f5f6a3e6ede684a9e7935fb04825b4c` |
| Type | `3` |
| Entries | `52,196` |
| Index records | `52,197` |
| Streams | `369` |
| Inflated bytes | `6,045,339` |
| Word encoding | `UTF-8` |
| Definition encoding | `UTF-8` |
| Entries with refs | `0` |
| Flags `1` count | `279` |
| Output `wordcount` | `52,196` |
| Output `.idx` size | `924,117` bytes |
| Output `.dict` size | `3,046,270` bytes |
| Output `.syn` | absent |
| Empty definitions | `0` |
| Duplicate headwords | `0` |
| Max headword bytes | `41` (`hougakukeidaigakuinkyoutsuunyuugakushiken`) |

Spot checks:

| Headword | Definition (exact) |
|---|---|
| `a-ban` | `アーバン, urban` |
| `a-bandezain` | `アーバンデザイン, urban design` |
| `chousho` | `調書 [ちょうしょ], protocol, preliminary memo\n:01 長所 [ちょうしょ], strong point` |
| `zutto` | `ずっと, consecutively, throughout, a lot` |
| `zuuzuushii` | `図々しい [ずうずうしい], impudent, shameless\n:01 図図しい [ずうずうしい], impudent, shameless` |

`chousho` and `zuuzuushii` verify multi-`<F>` handling and the preservation
of the `:01` source marker. The exact `.dict` size depends on the whitespace
rules in §6.4.1; if those rules change, update the golden size deliberately.

### 14.4 Additional regression sample (Hebrew)

If available:
`/home/hiepnguyen2/Downloads/lingoes/Vicon Hebrew-English Dictionary.ld2`

This file exercises independent encodings and non-ASCII headwords.

| Check | Expected |
|---|---|
| Version | `2.0` |
| Dictionary ID | `b1dc263a4ff0cc41847e2e04da189c52` |
| Entries | `87,588` |
| Streams | `613` |
| Inflated bytes | `10,036,036` |
| Word encoding | `UTF-16LE` |
| Definition encoding | `UTF-8` |
| Entries with refs | `0` |
| Output `.idx` size | `2,307,549` bytes |
| Output `.dict` size | `3,320,114` bytes |
| Empty definitions | `0` |

This sample is the primary proof that word and XML encodings must be detected
separately.

Notes: two Hebrew headwords contain a doubled space. The headword rule in
§6.3 collapses runs of spaces, so the expected `.idx` is `2,307,549` bytes
(2 bytes smaller than a naive `.strip()`-only conversion).

### 14.5 Reproducibility test

1. Run twice with `SOURCE_DATE_EPOCH=1734134400` (2024-12-14).
2. Compare SHA-256 of `.ifo`, `.idx`, `.dict` and `.syn`.
3. All hashes MUST match.

### 14.6 Compatibility test

When available, load the output in at least one real reader:

- `sdcv -l -d <dir>` and query a few words;
- GoldenDict: dictionary loads, headwords appear, definitions render;
- StarDict: dictionary loads and queries work.

If no reader is installed, `tests/test_readback.py` must parse the output
independently and assert:

- the dictionary is sorted with `stardict_strcmp`;
- every `.idx` record resolves to a valid `.dict` slice;
- every slice decodes as UTF-8;
- `wordcount == idx record count`;
- `idxfilesize == actual size`;
- `.ifo` has the required keys.

### 14.7 Fuzz / corruption tests

Feed truncated and mutated files (wrong offsets, oversized lengths, bad zlib
streams, negative/overflowing values). The converter must:

- never hang or allocate unbounded memory;
- never print a Python traceback to a normal user;
- exit 2/3 with an actionable message;
- leave no partial output directory.

---

## 15. Edge cases

| Case | Behavior |
|---|---|
| `.ldx` input | Exit 2, "LDX is not supported" |
| Wrong magic | Exit 2 |
| Final stream boundary != `limit` | Exit 2 |
| Empty dictionary | Exit 2 |
| `dict_type != 3` with valid alternate header | Parse best-effort; warn |
| `dict_type != 3` without alternate header | Exit 2 |
| UTF-16 odd byte length | Exit 3 |
| Headword with `|` | Split into main + synonyms |
| Duplicate headwords | Merge by default |
| Headword > 255 bytes | Truncate at code-point boundary, warn |
| Empty definition | Keep, warn |
| Empty headword | Skip, warn |
| `ref_count` points to self | Ignore, warn |
| `ref_count` out of range | Ignore, warn |
| CDATA plus wrapper | Use CDATA content |
| Multiple CDATA blocks | Use the first complete block |
| `<img>` tags | Remove, no resource output |
| `<br/>` in definition | Newline in text mode |
| HTML-only tags | Strip tags, keep text in text mode |
| Definition > 1 MiB | Truncate + warn |
| `.dict` > 4 GiB without `--large-file` | Exit 2 with hint |
| Output exists without `--force` | Exit 4 |
| Interrupted | Remove temp dir, exit 130 |

---

## 16. Future work

1. **HTML output refinements** on top of the implemented `--format html`
   mode: configurable link schemes, image handling and more tag coverage.
2. **Dictzip** `.dict.dz` using the DICT `RA` extra field, so output matches
   the StarDict recommendation.
3. **`.idx.gz`** output and `idxfilesize` handling.
4. **`.syn` from references** when the reference semantics clearly indicate
   alternate words.
5. **Streaming / external sort** for dictionaries with millions of entries.
6. **`.ldx`** support (shared container, different index semantics).
7. **Metadata extraction** from the opaque LD2 header if a reliable field is
   discovered.
8. **StarDict 3.0.0 / 64-bit** automatic switching based on actual size.
9. **GoldenDict link scheme** configuration for `<ref>`/`<Y>` links.
10. **GUI wrapper** (out of scope for this repository).

---

## 17. Decisions locked for v1

| Decision | Choice | Rationale |
|---|---|---|
| Primary output type | Plain text (`m`) | Simple, robust, matches sample |
| `.dict` compression | None (`.dict`) | No third-party `dictzip` dependency |
| Encoding detection | Per-region auto + overrides | Japanese and Hebrew differ |
| Duplicate headwords | Merge | Broad reader compatibility |
| Synonyms | Generated from `|` when present | Matches official LDF semantics |
| Unicode normalization | None by default | Preserve source bytes exactly |
| Output ordering | `stardict_strcmp` | StarDict requirement |
| Date | Current date / `SOURCE_DATE_EPOCH` | Reproducible tests |
| Error on unknown tags | Strip tag, keep text | Maximize recovered content |
| References | Direct only, own def first | No cycles, deterministic |
| Output atomicity | Temp dir + rename | Never leave partial output |

---

## Appendix A — Sample header dump (Japanese)

```text
00000000  3f 4c 44 32  98 c5 ab 78  bc af 1b 5a  ad 3b 4a aa   ?LD2...x...Z.;J.
00000010  d3 2b 0a c1  34 33 32 31  02 00 05 00  7f 5f 6a 3e   .+..4321....._j>
00000020  6e de 68 4a  9e 79 35 fb  04 82 5b 4c  01 00 00 00   n.hJ.y5...[L....
00000030  b1 00 00 00  c3 4a 94 c5  75 69 f5 47  88 e2 41 fc   .....J..ui.G..A.
00000040  ce ca 4f 5b  00 00 00 00  00 00 00 00  00 00 00 00   ..O[............
00000050  00 00 00 00  00 00 00 00  01 00 00 00  80 15 00 00   ................
```

- `u16(0x18) = 2`, `u16(0x1A) = 5` → version `2.5`.
- `file[0x1C:0x2C]` → dictionary ID.
- `u32(0x5C) = 0x1580`; `offset_data = 0x15E0`.

Summary at `0x15E0`:

```text
+0x00  03 00 00 00   type = 3
+0x04  37 e8 1d 00   limit = 0x1DFE1F
+0x08  90 2f 03 00   comp_header = 0x3458C
+0x0C  f2 f6 07 00   index_len = 521970
+0x10  d1 ee 06 00   words_len = 454353
+0x14  d8 58 4d 00   xml_len = 5069016
+0x18  93 b8 1a 00   comp_size = 1751187
+0x1C  00 00 00 00   permutation[0] = 0
+0x20  01 00 00 00   permutation[1] = 1
```

Compressed header at `0x3458C`:

```text
+0x00  9b 3e 5c 00   total_inflated = 6045339
+0x04  00 40 00 00   block_size = 16384
+0x08  00 00 00 00   reserved = 0
+0x0C  c1 1a 00 00   stream 0 end = 6849
+0x10  63 35 00 00   stream 1 end = 13667
...
```

---

## Appendix B — Reference entry walk-through

Raw record for entry `0` (10 bytes at inflated offset `0`):

```text
word_start = 0
xml_start  = 0
flags      = 0
ref_count  = 0
```

Next record (entry `1`) starts at inflated offset `10`:

```text
word_start = 5
xml_start  = 52
```

Therefore entry `0` uses:

```text
word_bytes = words[0:5]       = b"a-ban"
xml_bytes  = xml[0:52]        = b"<C><F><H /><I><N>アーバン, urban</N></I></F></C>"
```

After text conversion:

```text
a-ban  =>  アーバン, urban
```

A referenced entry (if `ref_count > 0`) would read `ref_count` u32 indexes
from the start of its word range, then the headword after them. The referenced
entries' XML fragments are appended after the entry's own fragment.

---

## Appendix C — Lingoes/LDF markup quick reference

From the official source-format page and observed LD2 fragments:

| Source syntax | Meaning | Text output |
|---|---|---|
| `main\|alt1\|alt2` | Alternate lookup words | `main`, plus `.syn` entries |
| `<b>…</b>` | Bold | inner text |
| `<i>…</i>` | Italic | inner text |
| `<u>…</u>` | Underline | inner text |
| `<sup>…</sup>` | Superscript | inner text |
| `<sub>…</sub>` | Subscript | inner text |
| `<br/>` | Line break | `\n` |
| `<font color="#RRGGBB">…</font>` | Colored text | inner text |
| `<ref>word</ref>` | Clickable reference | `word` |
| `&lt;`, `&gt;`, `&amp;` | Literal `<`, `>`, `&` | unescaped |
| `<C>`, `<F>`, `<I>`, `<N>` | Lingoes container tags | text only |
| `<H>`, `<L>` | Phonetic block | `[phonetic]` |
| `<U>`, `<M>` | Colored text (POS/meaning) | inner text |
| `<Y O="…">…</Y>` | Reference/link | inner text |

Container tags are implementation details of the compiler. Treat unknown
tags as transparent containers: remove the tags and keep the text.
