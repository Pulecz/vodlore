"""Shared fixtures for the vodlore test suite.

The package installs from src/ (uv editable); tests import `vodlore.*` directly.
Pure-logic tests use tiny committed fixtures (tests/fixtures/); the few media tests
generate synthetic clips with ffmpeg (see tests/helpers.py)."""

import sys
from pathlib import Path

import pytest

from vodlore import pictures

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(ROOT))  # so `from tests.helpers import ...` works everywhere


@pytest.fixture(autouse=True)
def no_youtube(monkeypatch):
    """No test asks YouTube for a picture: port 9 of this computer refuses at once."""
    monkeypatch.setattr(pictures, "URL", "http://127.0.0.1:9/{}.jpg")
    monkeypatch.setattr(pictures, "PAUSE", (0, 0))


@pytest.fixture(scope="session")
def root():
    return ROOT


@pytest.fixture(scope="session")
def fixtures():
    return FIXTURES
