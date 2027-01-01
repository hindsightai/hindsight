"""Shared fixtures for Hindsight-Grok unit tests."""

from __future__ import annotations

import pytest

from hindsight_grok import reset_config


@pytest.fixture(autouse=True)
def _reset_config():
    reset_config()
    yield
    reset_config()
