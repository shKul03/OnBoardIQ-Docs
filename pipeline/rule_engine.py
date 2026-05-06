"""Stage 4a — rule-based classifier + candidate-scoring engine.

Cheap, deterministic, transparent.  Uses ``KEYWORD_MAP`` from
``utils.text_utils`` so keyword maintenance is in one place.

New in Phase 1 (document-centric refactor):
  - ``extract_identity_fields``          — pull names / IDs / email / phone
  - ``score_document_against_all_candidates`` — score one doc vs every candidate
  - ``decide_best_match``                — apply threshold rules → DocumentDecision fields
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import config
from utils.logger import get_logger
from utils.text_utils import KEYWORD_MAP, clean_text

logger = get_logger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Shared output type  (ai_classifier returns the same shape)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ClassificationDecision:
    """Result of a single document-type classification call."""

    document_type: str          # one of config.DOCUMENT_TYPES or "Unknown"
    confidence: float           # [0.0, 1.0]
    matched_rules: list[str]    # keyword/rule ids that contributed
    reasoning: str = ""         # free text (AI classifier fills this)


# ─────────────────────────────────────────────────────────────────────────────
# Document-type classifier (unchanged from Phase 1 original)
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
# Identity-field extractor
# ─────────────────────────────────────────────────────────────────────────────

# Words that appear capitalised in official documents but are NOT person names
_NON_NAME_WORDS: frozenset[str] = frozenset({
    "Government", "Govt", "India", "Republic", "Date", "Address", "Name",
    "City", "State", "District", "Signature", "Number", "Code", "Type",
    "Authority", "Department", "Ministry", "Office", "Director", "Manager",
    "Chairman", "President", "Officer", "Commissioner", "Secretary",
    "Board", "Court", "Bank", "University", "College", "School",
    "Hospital", "Institute", "Centre", "Center", "Trust", "Society",
    "Limited", "Private", "Public", "National", "International", "Central",
    "North", "South", "East", "West", "Male", "Female", "Other",
    "Yes", "No", "New", "Old", "First", "Last", "Date", "Place",
    "Pin", "Zip", "Post", "Road", "Street", "Lane", "Nagar", "Colony",
    "Ward", "Block", "Floor", "Near", "Opp", "Behind", "Village",
    "Taluka", "Tehsil", "Sub", "Main", "Area", "Zone", "Region",
    "Income", "Tax", "Salary", "Pay", "Basic", "Gross", "Net",
    "Account", "Balance", "Credit", "Debit", "Transaction", "Transfer",
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
})

_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)
_PHONE_RE = re.compile(
    r"(?:\+91[\s\-]?)?(?:0)?([6-9]\d{9})\b"
)
_AADHAAR_RE = re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")
_CAPITALIZED_RE = re.compile(r"\b([A-Z][a-z]{1,24})\b")


def extract_identity_fields(text: str) -> dict[str, Any]:
    """Extract names, IDs, email, and phone from document text.

    Returns
    -------
    dict with keys:
        names  : list[str]   — 2-to-4-word capitalized sequences (person names)
        ids    : list[str]   — Aadhaar-pattern 12-digit numbers
        email  : str | None  — first email address found
        phone  : str | None  — first Indian mobile number (10 digits)
    """
    cleaned = clean_text(text)

    # ── Email ─────────────────────────────────────────────────────────────
    email_match = _EMAIL_RE.search(cleaned)
    email: str | None = email_match.group(0).lower() if email_match else None

    # ── Phone ─────────────────────────────────────────────────────────────
    phone: str | None = None
    for m in _PHONE_RE.finditer(cleaned):
        digits = re.sub(r"\D", "", m.group(0))[-10:]
        if len(digits) == 10:
            phone = digits
            break

    # ── Aadhaar-style IDs ─────────────────────────────────────────────────
    ids: list[str] = [
        re.sub(r"\s", "", m.group(0)) for m in _AADHAAR_RE.finditer(cleaned)
    ]

    # ── Person names: runs of 2-4 capitalised words not in blacklist ───────
    cap_words = _CAPITALIZED_RE.findall(cleaned)
    names: list[str] = []
    i = 0
    while i < len(cap_words):
        run: list[str] = []
        j = i
        while j < len(cap_words) and cap_words[j] not in _NON_NAME_WORDS and len(run) < 4:
            run.append(cap_words[j])
            j += 1
        if len(run) >= 2:
            candidate_name = " ".join(run)
            if candidate_name not in names:
                names.append(candidate_name)
            i = j
        else:
            i += 1

    return {"names": names, "ids": ids, "email": email, "phone": phone}


# ─────────────────────────────────────────────────────────────────────────────
# Document-centric candidate scorer
# ─────────────────────────────────────────────────────────────────────────────

def score_document_against_all_candidates(
    text: str,
    candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Score a document's text against every candidate.

    Parameters
    ----------
    text
        Cleaned plain text of the document segment.
    candidates
        List of dicts with keys: ``candidate_id``, ``candidate_name``,
        optionally ``email`` and ``phone``.

    Returns
    -------
    list[dict]
        One entry per candidate, keys:
        ``candidate_id``, ``candidate_name``, ``score``, ``matched_fields``.
        Sorted by score descending.

    Scoring tiers (cumulative, capped at 1.0)
    -----------------------------------------
    Candidate ID exact in text      +1.00
    Full name exact (case-ins.)     +0.90
    Email match                     +0.85
    Phone match (last 10 digits)    +0.85
    Both first AND last name found  +0.70
    First name OR last name only    +0.30
    """
    text_lower = clean_text(text).lower()
    text_digits = re.sub(r"\D", "", text_lower)
    results: list[dict[str, Any]] = []

    for cand in candidates:
        cid = str(cand.get("candidate_id", "")).strip().lower()
        cname = str(cand.get("candidate_name", "")).strip()
        cname_lower = cname.lower()
        email = str(cand.get("email", "")).strip().lower()
        phone_raw = re.sub(r"\D", "", str(cand.get("phone", "")))
        phone = phone_raw[-10:] if len(phone_raw) >= 10 else ""

        score = 0.0
        matched: list[str] = []

        # Tier 1: Candidate ID
        if cid and cid in text_lower:
            score += 1.00
            matched.append("candidate_id")

        # Tier 2: Full name exact
        if cname_lower and cname_lower in text_lower:
            score += 0.90
            matched.append("full_name")

        # Tier 3: Email
        if email and email in text_lower:
            score += 0.85
            matched.append("email")

        # Tier 4: Phone (last 10 digits)
        if phone and len(phone) == 10 and phone in text_digits:
            score += 0.85
            matched.append("phone")

        # Tiers 5/6: Name parts (only if full name not already matched)
        if "full_name" not in matched:
            parts = cname_lower.split()
            first = parts[0] if parts else ""
            last = parts[-1] if len(parts) > 1 else ""
            first_found = len(first) > 2 and first in text_lower
            last_found = len(last) > 2 and last in text_lower
            if first_found and last_found:
                score += 0.70
                matched.append("first_and_last_name")
            elif first_found or last_found:
                score += 0.30
                matched.append("partial_name")

        score = min(score, 1.0)
        results.append({
            "candidate_id": str(cand.get("candidate_id", "")),
            "candidate_name": cname,
            "score": score,
            "matched_fields": matched,
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Decision maker
# ─────────────────────────────────────────────────────────────────────────────

# Match-status → action mapping
_STATUS_ACTION: dict[str, str] = {
    "matched":          "save_to_candidate_folder",
    "needs_review":     "send_to_review",
    "wrong_person":     "save_to_wrong_person",
    "unknown_document": "save_to_unknown",
    "duplicate":        "save_to_duplicates",
    "error":            "log_error",
}


def decide_best_match(
    scores: list[dict[str, Any]],
    document_type: str,
    document_confidence: float,
    extracted_names: list[str],
) -> dict[str, Any]:
    """Apply threshold logic to scored candidates and return a decision dict.

    Parameters
    ----------
    scores
        Output of ``score_document_against_all_candidates``.
    document_type
        Classified document type (or "Unknown").
    document_confidence
        Confidence of the document-type classification.
    extracted_names
        Names extracted from the document text.

    Returns
    -------
    dict with keys:
        match_status, best_candidate_id, best_candidate_name,
        best_score, second_best_candidate_id, second_best_score,
        action, remarks

    Match-status rules (evaluated in priority order)
    ------------------------------------------------
    matched          best_score ≥ 0.85 AND gap ≥ 0.15
    needs_review     0.65 ≤ best_score < 0.85
                     OR (best_score ≥ 0.85 AND gap < 0.15)
    wrong_person     best_score < 0.65
                     AND document_type is known (not Unknown)
                     AND document_confidence ≥ 0.50
                     AND at least one name extracted
    unknown_document document_type is Unknown OR document_confidence < 0.50
                     (catch-all for low-quality or unidentifiable docs)
    """
    best = scores[0] if scores else {}
    second = scores[1] if len(scores) > 1 else {}

    best_id = best.get("candidate_id", "")
    best_name = best.get("candidate_name", "")
    best_score = best.get("score", 0.0)
    second_id = second.get("candidate_id", "")
    second_score = second.get("score", 0.0)
    gap = best_score - second_score
    matched_fields = best.get("matched_fields", [])

    # ── Determine match_status ─────────────────────────────────────────────

    doc_type_known = (document_type not in ("Unknown", "")) and document_confidence >= 0.50

    if best_score >= 0.85 and gap >= 0.15:
        status = "matched"
        remarks = (
            f"High-confidence match: score={best_score:.2f}, gap={gap:.2f}, "
            f"fields={matched_fields}"
        )

    elif best_score >= 0.85 and gap < 0.15:
        status = "needs_review"
        remarks = (
            f"Ambiguous: best_score={best_score:.2f} but gap={gap:.2f} < 0.15; "
            f"second best is {second_name(second)}. Matched fields: {matched_fields}"
        )

    elif 0.65 <= best_score < 0.85:
        status = "needs_review"
        remarks = (
            f"Below auto-accept: score={best_score:.2f} "
            f"(threshold 0.85). Matched fields: {matched_fields}"
        )

    elif best_score < 0.65 and doc_type_known and extracted_names:
        # Document type is clear and has names, but none belong to a known candidate
        status = "wrong_person"
        names_str = ", ".join(extracted_names[:3])
        remarks = (
            f"Names found in document ({names_str}) do not match any candidate "
            f"(best_score={best_score:.2f} < 0.65). Document appears to belong "
            f"to someone not in the candidate list."
        )
        # Clear the candidate for wrong-person routing
        best_id = ""
        best_name = ""

    else:
        # Document type unknown OR too little signal to determine anything
        status = "unknown_document"
        reason_parts = []
        if document_type in ("Unknown", ""):
            reason_parts.append("document type could not be determined")
        if document_confidence < 0.50:
            reason_parts.append(f"doc_confidence={document_confidence:.2f} < 0.50")
        if best_score < 0.65:
            reason_parts.append(f"best_candidate_score={best_score:.2f} < 0.65")
        if not extracted_names:
            reason_parts.append("no names extracted")
        remarks = "Unknown document: " + "; ".join(reason_parts)
        best_id = ""
        best_name = ""

    return {
        "match_status": status,
        "best_candidate_id": best_id,
        "best_candidate_name": best_name,
        "best_score": best_score,
        "second_best_candidate_id": second_id,
        "second_best_score": second_score,
        "action": _STATUS_ACTION[status],
        "remarks": remarks,
    }


def second_name(second: dict[str, Any]) -> str:
    """Helper for remarks formatting."""
    n = second.get("candidate_name", "")
    s = second.get("score", 0.0)
    return f"{n} ({s:.2f})" if n else "none"


# ─────────────────────────────────────────────────────────────────────────────
# Regex boosts (used by classify)
# ─────────────────────────────────────────────────────────────────────────────

_AADHAAR_CLASSIFY_RE = re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_PASSPORT_MRZ_RE = re.compile(r"P[<A-Z]{1}IND[A-Z<]{39}", re.IGNORECASE)
_IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")


def _regex_bonus(doc_type: str, text_lower: str) -> float:
    """Additional confidence from strong unique regex patterns."""
    text_upper = text_lower.upper()
    if doc_type == "Aadhaar" and _AADHAAR_CLASSIFY_RE.search(text_lower):
        return 0.25
    if doc_type == "PAN" and _PAN_RE.search(text_upper):
        return 0.25
    if doc_type == "Passport" and _PASSPORT_MRZ_RE.search(text_upper):
        return 0.20
    if doc_type == "Bank Statement" and _IFSC_RE.search(text_upper):
        return 0.15
    return 0.0
