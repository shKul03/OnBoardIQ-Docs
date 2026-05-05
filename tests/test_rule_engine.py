"""Tests for `pipeline.rule_engine`.

These are signature-level placeholders; they will start passing once
Phase 1 implements the engine. Each test names the document type the
fixture text should resolve to.
"""
from __future__ import annotations

import pytest

from pipeline import rule_engine


pytestmark = pytest.mark.skip(reason="rule_engine is implemented in Phase 1")


def test_classify_aadhaar_from_12_digit_pattern() -> None:
    text = "Government of India  1234 5678 9012  Aadhaar"
    decision = rule_engine.classify(text)
    assert decision.document_type == "Aadhaar"
    assert decision.confidence > 0.8


def test_classify_pan_from_format() -> None:
    text = "Permanent Account Number ABCDE1234F Income Tax Department"
    decision = rule_engine.classify(text)
    assert decision.document_type == "PAN"


def test_classify_unknown_returns_low_confidence() -> None:
    decision = rule_engine.classify("random unrelated text")
    assert decision.document_type == "Unknown"
    assert decision.confidence < 0.5


def test_list_rules_covers_every_canonical_type() -> None:
    import config

    rules = rule_engine.list_rules()
    for doc_type in config.DOCUMENT_TYPES:
        assert doc_type in rules
