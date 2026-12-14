"""Shared fixtures for the ld2conv test suite."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
for entry in (str(SRC), str(FIXTURES)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

SAMPLE_PATH = Path(
    "/home/hiepnguyen2/Downloads/lingoes/"
    "Romanized Japanese to Japanese and English Dictionary.ld2"
)
HEBREW_PATH = Path(
    "/home/hiepnguyen2/Downloads/lingoes/Vicon Hebrew-English Dictionary.ld2"
)


@pytest.fixture
def sample_path() -> Path:
    if not SAMPLE_PATH.exists():
        pytest.skip("reference Japanese dictionary is not available")
    return SAMPLE_PATH


@pytest.fixture
def hebrew_path() -> Path:
    if not HEBREW_PATH.exists():
        pytest.skip("reference Hebrew dictionary is not available")
    return HEBREW_PATH


@pytest.fixture
def small_entries():
    return [
        ("alpha", "<C><F><H /><I><N>first letter</N></I></F></C>"),
        ("beta", "<C><F><H /><I><N>second letter</N></I></F></C>"),
        ("gamma", "<C><F><H /><I><N>third letter</N></I></F></C>"),
    ]
