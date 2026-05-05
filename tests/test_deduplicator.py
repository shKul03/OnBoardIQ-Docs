"""Tests for `pipeline.deduplicator`."""
from __future__ import annotations

import pytest

from pipeline import deduplicator


pytestmark = pytest.mark.skip(reason="deduplicator is implemented in Phase 1")


def test_byte_duplicate_detects_identical_bytes() -> None:
    assert deduplicator._byte_duplicate(b"abc", b"abc") is True
    assert deduplicator._byte_duplicate(b"abc", b"abd") is False


def test_perceptual_duplicate_off_by_default() -> None:
    # Feature flag is off in tests; should return False, not raise.
    assert deduplicator._perceptual_duplicate(b"a", b"b") is False


def test_semantic_duplicate_off_by_default() -> None:
    assert deduplicator._semantic_duplicate("hello world", "hello world") is False
