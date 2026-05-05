"""Tests for `pipeline.ai_classifier`.

The Ollama client is mocked so the suite runs without a live daemon.
"""
from __future__ import annotations

import pytest

from pipeline import ai_classifier


pytestmark = pytest.mark.skip(reason="ai_classifier is implemented in Phase 1")


def test_classify_returns_canonical_type(mocker) -> None:
    mocker.patch.object(
        ai_classifier,
        "_build_prompt",
        return_value="prompt",
    )
    # Phase 1 will use the `ollama` package; tests will mock that client.
    decision = ai_classifier.classify_document("some passport text")
    assert decision.document_type in {
        "Aadhaar", "PAN", "Passport", "Degree", "Resume",
        "Experience Letter", "Payslip", "Bank Statement",
        "Photo", "Address Proof", "Unknown",
    }
    assert 0.0 <= decision.confidence <= 1.0


def test_health_check_returns_bool(mocker) -> None:
    assert isinstance(ai_classifier.health_check(), bool)
