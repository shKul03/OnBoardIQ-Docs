"""Stage 4a — rule-based classifier.

Cheap, deterministic, transparent.  Uses ``KEYWORD_MAP`` from
``utils.text_utils`` so keyword maintenance is in one place.
"""
from __future__ import annotations

from dataclasses import dataclass

import config
from utils.logger import get_logger
from utils.text_utils import KEYWORD_MAP, clean_text

logger = get_logger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Shared output type  (ai_classifier returns the same shape)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ClassificationDecision:
    """Result of a single classification call."""

    document_type: str          # one of config.DOCUMENT_TYPES or "Unknown"
    confidence: float           # [0.0, 1.0]
    matched_rules: list[str]    # keyword/rule ids that contributed
    reasoning: str = ""         # free text (AI classifier fills this)


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def classify(text: str) -> ClassificationDecision:
    """Classify a document by regex / keyword rules.

    Inputs
    ------
    text
        Plain text from ``text_extractor.extract_text``.

    Outputs
    -------
    ClassificationDecision
        - ``document_type``: best-match label or "Unknown".
        - ``confidence``: hits / total_keywords capped at 0.95.
          Bonus of +0.10 applied when a strong unique pattern (Aadhaar
          12-digit / PAN alpha-numeric format / Passport MRZ) is present.
        - ``matched_rules``: keywords that scored.

    Phase 1
        Hand-written rules + regex boosts per document type.
    """
    text_lower = clean_text(text).lower()

    best_type = "Unknown"
    best_confidence = 0.0
    best_hits: list[str] = []

    for doc_type, keywords in KEYWORD_MAP.items():
        if not keywords:
            # Photo detected separately below
            continue

        hits = [kw for kw in keywords if kw in text_lower]
        if not hits:
            continue

        base_score = min(len(hits) / len(keywords), 0.95)
        bonus = _regex_bonus(doc_type, text_lower)
        score = min(base_score + bonus, 0.95)

        if score > best_confidence:
            best_confidence = score
            best_type = doc_type
            best_hits = hits

    # Photo: image-only page with near-zero text
    if len(text_lower.strip()) < 20 and best_confidence < 0.30:
        return ClassificationDecision(
            document_type="Photo",
            confidence=0.80,
            matched_rules=["image_only_page"],
        )

    return ClassificationDecision(
        document_type=best_type,
        confidence=best_confidence,
        matched_rules=best_hits,
    )


def list_rules() -> dict[str, list[str]]:
    """Return the keyword catalogue per document type."""
    return {k: list(v) for k, v in KEYWORD_MAP.items()}


# ─────────────────────────────────────────────────────────────────────────────
# Regex boosts
# ─────────────────────────────────────────────────────────────────────────────

import re

_AADHAAR_RE = re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")          # 12-digit UID
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")                  # PAN format
_PASSPORT_MRZ_RE = re.compile(r"P[<A-Z]{1}IND[A-Z<]{39}", re.IGNORECASE)
_IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")              # IFSC code


def _regex_bonus(doc_type: str, text_lower: str) -> float:
    """Additional confidence from strong unique regex patterns."""
    text_upper = text_lower.upper()
    if doc_type == "Aadhaar" and _AADHAAR_RE.search(text_lower):
        return 0.25
    if doc_type == "PAN" and _PAN_RE.search(text_upper):
        return 0.25
    if doc_type == "Passport" and _PASSPORT_MRZ_RE.search(text_upper):
        return 0.20
    if doc_type == "Bank Statement" and _IFSC_RE.search(text_upper):
        return 0.15
    return 0.0
