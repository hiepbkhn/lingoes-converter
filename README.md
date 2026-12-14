# ld2conv — Lingoes LD2 to StarDict converter

A small, dependency-free Python command-line tool that converts Lingoes
`.ld2` dictionaries into [StarDict](https://en.wikipedia.org/wiki/StarDict)
dictionaries readable by StarDict, GoldenDict, sdcv, KOReader and similar
applications.

The binary LD2 container is undocumented; the parser follows the layout
described in [`.commandcode/spec/spec.md`](.commandcode/spec/spec.md) and is
validated against real dictionaries.

## Features

- Reads normal Lingoes `.ld2` files (dictionary type 3).
- Detects headword and definition encodings independently
  (UTF-8, EUC-JP, UTF-16LE, UTF-16BE), with manual overrides.
- Converts Lingoes/LDF markup to plain text (default) or StarDict HTML.
- Writes StarDict 2.4.2: `.ifo`, sorted `.idx`, uncompressed `.dict`.
- Generates `.syn` from `main|alt` headwords when present.
- Atomic output: a failed or interrupted run leaves no partial dictionary.
- Reproducible output with `SOURCE_DATE_EPOCH`.
- No runtime third-party dependencies.

## Install

```bash
python -m pip install -e .
```

Python 3.9 or newer is required.

## Usage

```bash
ld2conv "Dictionary.ld2"
# or
python -m ld2conv "Dictionary.ld2"
```

By default the result is written to
`<input directory>/<input stem>.stardict/` containing:

```
<basename>.ifo
<basename>.idx
<basename>.dict
<basename>.syn   (only when synonyms exist)
```

Common options:

```bash
# Choose the output directory and dictionary name
ld2conv input.ld2 -o out/ --basename my-dict --bookname "My Dictionary"

# Parse and report without writing anything
ld2conv input.ld2 --check-only --verbose

# Force encodings when auto-detection is wrong
ld2conv input.ld2 --word-encoding utf-16-le --definition-encoding utf-8

# Machine-readable summary
ld2conv input.ld2 --json
```

Run `ld2conv --help` for the full option list.

### Exit codes

| Code | Meaning |
|---:|---|
| `0` | Success (warnings allowed) |
| `1` | Unexpected internal error |
| `2` | Invalid or unsupported LD2 input |
| `3` | Encoding detection or decoding failure |
| `4` | Output exists, permission denied, or I/O error |
| `130` | Interrupted |

## Output format

The default profile is deliberately conservative:

- StarDict version `2.4.2` (32-bit offsets; use `--large-file` for 3.0.0);
- one meaning type, `m` for text or `h` for HTML;
- UTF-8 everywhere;
- uncompressed `.dict`;
- `.idx` sorted with StarDict's `stardict_strcmp()` semantics.

## Limitations

- `.ldx` containers and embedded resources (images, audio) are not supported.
- Dictzip `.dict.dz` is not produced; `.dict` is plain.
- Very large dictionaries are held in memory; use `--max-inflated-size` to
  guard against unexpected inputs.
- LD2 header fields whose meaning is unknown are ignored rather than guessed.

## Development

```bash
python -m pip install -e ".[dev]"
pytest
ruff check src tests
```

The optional reference tests use local dictionaries and are skipped when the
files are not present. Dictionary content is never committed to this
repository.

## License

MIT. This tool contains no dictionary data.
