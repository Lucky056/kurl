"""Tests for utils.auth.secrets_match."""

import pytest

from utils.auth.secrets_match import secrets_match


@pytest.mark.parametrize("value", ["expected", " expected "])
def test_matches(value):
    assert secrets_match(value, "expected") is True


@pytest.mark.parametrize(
    "value, expected",
    [("wrong", "expected"), ("café", "expected"), ("", "expected"), (None, "expected"), ("", ""), ("value", None)],
)
def test_rejects(value, expected):
    assert secrets_match(value, expected) is False
