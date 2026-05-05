"""Text manipulation helpers: cleaning, chunking, similarity, keyword maps.

``KEYWORD_MAP`` is the canonical source of classification signals shared by
``pipeline.segmenter`` and ``pipeline.rule_engine``.
"""
from __future__ import annotations

import re
from typing import Iterable

import config
from utils.logger import get_logger

logger = get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Canonical keyword / phrase map  (Phase 1 + shared by segmenter & rule_engine)
# ─────────────────────────────────────────────────────────────────────────────

KEYWORD_MAP: dict[str, list[str]] = {
    "Aadhaar": [
        "aadhaar",
        "aadhar",
        "uid",
        "uidai",
        "unique identification authority of india",
        "enrollment no",
        "आधार",
        "government of india",           # often appears on Aadhaar
        "dob",                           # always present on Aadhaar
        "vid",                           # virtual ID
    ],
    "PAN": [
        "permanent account number",
        "income tax department",
        "pan card",
        "pan no",
        "govt. of india",
        "income tax",
        "अायकर",
        "pancard",
    ],
    "Passport": [
        "republic of india",
        "passport no",
        "passport number",
        "place of issue",
        "date of expiry",
        "nationality",
        "given name / surname",
        "type / country code",
    ],
    "Degree": [
        "bachelor of",
        "master of",
        "doctor of",
        "university",
        "convocation",
        "awarded the degree",
        "bachelor's degree",
        "master's degree",
        "diploma",
        "certificate",
        "this is to certify that",
        "has successfully completed",
    ],
    "Resume": [
        "curriculum vitae",
        "career objective",
        "professional summary",
        "work experience",
        "technical skills",
        "references",
        "objective",
        "projects",
        "internship",
        "achievements",
        "hobbies",
    ],
    "Experience Letter": [
        "experience letter",
        "relieving letter",
        "this is to certify",
        "employed with us",
        "employed with",
        "designation",
        "service",
        "to whomsoever it may concern",
        "relieved from",
        "last working day",
    ],
    "Payslip": [
        "salary slip",
        "pay slip",
        "payslip",
        "basic pay",
        "basic salary",
        "gross salary",
        "net pay",
        "net salary",
        "pf deduction",
        "provident fund",
        "hra",
        "house rent allowance",
        "tds",
        "employee code",
        "deductions",
    ],
    "Bank Statement": [
        "account statement",
        "statement of account",
        "opening balance",
        "closing balance",
        "transaction date",
        "ifsc",
        "account number",
        "account no",
        "cheque",
        "credit",
        "debit",
        "balance",
    ],
    "Photo": [],           # detected by image-only pages (no / very little text)
    "Address Proof": [
        "residence",
        "permanent address",
        "present address",
        "hereby certify that",
        "residing at",
        "domicile",
        "voter id",
        "voter identification",
        "electricity bill",
        "telephone bill",
        "gas bill",
        "ration card",
    ],
}

# ─────────────────────────────────────────────────────────────────────────────
# Text utilities
# ─────────────────────────────────────────────────────────────────────────────

_WHITESPACE_RE = re.compile(r"\s+")
_PAGE_MARKER_RE = re.compile(r"\[PAGE \d+\]")


def clean_text(text: str) -> str:
    """Normalize whitespace and strip control characters."""
    if not text:
        return ""
    text = text.replace("\x00", " ")
    text = _WHITESPACE_RE.sub(" ", text)
    return text.strip()


def strip_page_markers(text: str) -> str:
    """Remove ``[PAGE N]`` markers inserted by text_extractor."""
    return _PAGE_MARKER_RE.sub("", text).strip()


def split_into_pages(text: str) -> list[tuple[int, str]]:
    """Parse ``[PAGE N]`` markers and return ``(page_num, page_text)`` pairs."""
    segments = re.split(r"\[PAGE (\d+)\]", text)
    pages: list[tuple[int, str]] = []
    i = 1
    while i < len(segments):
        page_num = int(segments[i])
        page_text = segments[i + 1].strip() if i + 1 < len(segments) else ""
        pages.append((page_num, page_text))
        i += 2
    return pages


def chunk_text(text: str, *, max_chars: int = config.MAX_CHUNK_SIZE) -> list[str]:
    """Split text into chunks ≤ ``max_chars``, preferring sentence boundaries."""
    text = clean_text(text)
    if not text:
        return [""]
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            boundary = text.rfind(". ", start, end)
            if boundary > start + max_chars // 2:
                end = boundary + 1
        chunks.append(text[start:end].strip())
        start = end
    return chunks


def jaccard_similarity(a: str, b: str) -> float:
    """Token-set Jaccard similarity in [0, 1]."""
    sa = set(clean_text(a).lower().split())
    sb = set(clean_text(b).lower().split())
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def semantic_similarity(a: str, b: str) -> float:
    """Embedding-based cosine similarity (Phase 2). Returns 0.0 in Phase 1."""
    if not config.ENABLE_ADVANCED_DEDUP:
        return 0.0
    # PHASE 2: Implement this in Prompt 2
    raise NotImplementedError("semantic_similarity is implemented in Phase 2")


def keyword_hits(text: str, keywords: Iterable[str]) -> dict[str, int]:
    """Count case-insensitive occurrences of each keyword in ``text``."""
    haystack = clean_text(text).lower()
    return {kw: haystack.count(kw.lower()) for kw in keywords}


def dominant_doc_type(text: str, threshold: float = 0.0) -> tuple[str, float]:
    """Return the best-matching document type and its score for ``text``.

    Score = (total keyword hits for type) / (number of keywords for type).
    Returns ``("Unknown", 0.0)`` when no type clears ``threshold``.
    """
    text_lower = clean_text(text).lower()
    best_type = "Unknown"
    best_score = 0.0

    for doc_type, keywords in KEYWORD_MAP.items():
        if not keywords:
            continue
        hits = sum(1 for kw in keywords if kw in text_lower)
        score = min(hits / len(keywords), 0.95)
        if score > best_score:
            best_score = score
            best_type = doc_type

    if best_score < threshold:
        return "Unknown", 0.0

    # Special case: image pages (very short text) → Photo
    if len(text_lower.strip()) < 20:
        return "Photo", 0.80

    return best_type, best_score
