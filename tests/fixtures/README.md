# Test fixtures

`ld2_builder.py` builds small, structurally valid Lingoes LD2 files without
shipping any dictionary content.

It writes the same container layout the parser consumes:

1. a 0x60-byte header with magic, version, dictionary ID and `offset_data`;
2. the summary block with section lengths, limits and the permutation table;
3. the compressed-data header and variable-length zlib stream table;
4. one or more zlib streams;
5. 10-byte index records plus a sentinel;
6. the word area (with optional reference lists) and the XML area.

Typical use:

```python
from ld2_builder import build_ld2

build_ld2(
    tmp_path / "mini.ld2",
    [("alpha", "<C><F><H /><I><N>first letter</N></I></F></C>")],
    streams=2,
)
```

Options cover the cases the unit tests need: multiple streams, UTF-8 /
UTF-16LE / EUC-JP text, entry flags, reference lists, an alternate
dictionary header (`dict_type != 3`), a custom permutation table and an
intentionally wrong sentinel.

Helpers such as `patch_bytes()`, `patch_u32()`, `find_comp_header()` and
`find_data_start()` let tests corrupt one field at a time instead of
hand-editing binary files.
