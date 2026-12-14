from __future__ import annotations

from pathlib import Path

import pytest

from ld2_builder import build_ld2_bytes
from ld2conv.errors import Ld2Error
from ld2conv.ld2 import Ld2File


def _mutations(data: bytes, step: int):
    for offset in range(0, len(data), step):
        mutated = bytearray(data)
        mutated[offset] ^= 0xFF
        yield offset, bytes(mutated)


def test_mutations_fail_cleanly(tmp_path: Path) -> None:
    data = build_ld2_bytes(
        [
            ("alpha", "<C><F><N>first</N></F></C>"),
            ("beta", "<C><F><N>second</N></F></C>"),
            ("gamma", "<C><F><N>third</N></F></C>"),
        ],
        streams=2,
    )
    path = tmp_path / "mutated.ld2"
    step = max(1, len(data) // 40)

    for offset, mutated in _mutations(data, step):
        path.write_bytes(mutated)
        try:
            reader = Ld2File(path)
        except Ld2Error:
            continue
        # A mutation in unused padding can still produce a valid file.
        list(reader.iter_raw_entries())


def test_truncations_fail_cleanly(tmp_path: Path) -> None:
    data = build_ld2_bytes([("alpha", "<C><N>first</N></C>")])
    path = tmp_path / "truncated.ld2"
    for cut in (0, 4, 0x60, len(data) // 3, len(data) // 2, len(data) - 2):
        path.write_bytes(data[:cut])
        with pytest.raises(Ld2Error):
            Ld2File(path)


def test_no_partial_output_on_corrupt_input(tmp_path: Path, capsys) -> None:
    from ld2conv.cli import main

    data = build_ld2_bytes([("alpha", "<C><N>first</N></C>")])
    path = tmp_path / "bad.ld2"
    path.write_bytes(data[: len(data) // 2])
    output = tmp_path / "bad.stardict"

    code = main([str(path), "-o", str(output)])
    assert code == 2
    assert not output.exists()


def test_compressed_payload_mutation(tmp_path: Path) -> None:
    data = build_ld2_bytes([("alpha", "<C><N>first</N></C>")], streams=1)
    mutated = bytearray(data)
    mutated[-2] ^= 0x5A
    path = tmp_path / "mutated.ld2"
    path.write_bytes(bytes(mutated))
    with pytest.raises(Ld2Error):
        Ld2File(path)
