"""Stage 1 — load the candidate roster and bind documents to candidates."""
from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

import config
from utils.logger import get_logger

if TYPE_CHECKING:
    from pipeline.orchestrator import CandidateRecord, DocumentRecord

logger = get_logger(__name__)

# Acceptable column name variants → canonical key
_COL_ALIASES: dict[str, str] = {
    "candidate_id": "candidate_id",
    "candidateid": "candidate_id",
    "id": "candidate_id",
    "emp_id": "candidate_id",
    "employee_id": "candidate_id",
    "candidate_name": "candidate_name",
    "candidatename": "candidate_name",
    "name": "candidate_name",
    "full_name": "candidate_name",
    "fullname": "candidate_name",
}


def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Lower-case, strip whitespace, collapse spaces to underscores."""
    df.columns = [
        re.sub(r"\s+", "_", str(c).strip().lower()) for c in df.columns
    ]
    # Remap aliases
    rename_map = {c: _COL_ALIASES[c] for c in df.columns if c in _COL_ALIASES}
    return df.rename(columns=rename_map)


def load_candidates(excel_path: Path) -> list["CandidateRecord"]:
    """Parse the candidate roster Excel into typed records.

    Expected columns (case-insensitive): ``candidate_id``, ``candidate_name``.
    Any additional columns are stored verbatim under ``CandidateRecord.extra``.

    Inputs
    ------
    excel_path
        Path to the .xlsx file.

    Outputs
    -------
    list[CandidateRecord]

    Raises
    ------
    ValueError
        If required columns are absent or the file cannot be opened.
    """
    from pipeline.orchestrator import CandidateRecord  # lazy — avoids circular import

    try:
        df = pd.read_excel(excel_path, dtype=str)
    except Exception as exc:
        raise ValueError(f"Cannot open candidate Excel '{excel_path}': {exc}") from exc

    df = _normalise_columns(df)
    df = df.dropna(how="all")

    missing = {"candidate_id", "candidate_name"} - set(df.columns)
    if missing:
        raise ValueError(
            f"Candidate Excel is missing columns: {missing}. "
            f"Found: {list(df.columns)}"
        )

    candidates: list[CandidateRecord] = []
    for _, row in df.iterrows():
        extra = {
            k: str(v).strip()
            for k, v in row.items()
            if k not in ("candidate_id", "candidate_name") and pd.notna(v)
        }
        candidates.append(
            CandidateRecord(
                candidate_id=str(row["candidate_id"]).strip(),
                candidate_name=str(row["candidate_name"]).strip(),
                extra=extra,
            )
        )

    logger.info("loaded %d candidates from %s", len(candidates), excel_path)
    return candidates


# ─────────────────────────────────────────────────────────────────────────────


def _match_score(candidate: "CandidateRecord", text_lower: str, stem_lower: str) -> float:
    """Return the best confidence for matching *candidate* against a document."""
    cid = candidate.candidate_id.lower()
    name = candidate.candidate_name.lower()
    parts = name.split()

    # 1. Candidate ID in filename stem
    if cid and cid in stem_lower:
        return 1.0

    # 2. Full name in filename stem (spaces → underscores)
    if name.replace(" ", "_") in stem_lower or name.replace(" ", "") in stem_lower:
        return 1.0

    # 3. Candidate ID in extracted text
    if cid and cid in text_lower:
        return 1.0

    # 4. Email in text
    email = candidate.extra.get("email", "").lower()
    if email and email in text_lower:
        return 0.95

    # 5. Phone match (last 10 digits)
    phone_raw = candidate.extra.get("phone", "")
    phone_digits = re.sub(r"\D", "", phone_raw)[-10:]
    if phone_digits and len(phone_digits) == 10:
        text_digits = re.sub(r"\D", " ", text_lower)
        if phone_digits in re.sub(r"\s", "", text_digits):
            return 0.95

    # 6. Full name in text
    if name in text_lower:
        return 0.90

    # 7. Both first AND last name in text
    if len(parts) >= 2:
        first, last = parts[0], parts[-1]
        if len(first) > 2 and len(last) > 2 and first in text_lower and last in text_lower:
            return 0.85

    # 8. First OR last name (partial)
    if parts and len(parts[0]) > 3 and parts[0] in text_lower:
        return 0.60
    if len(parts) > 1 and len(parts[-1]) > 3 and parts[-1] in text_lower:
        return 0.60

    return 0.0


def bind_to_candidates(
    documents: list["DocumentRecord"],
    candidates: list["CandidateRecord"],
) -> list["DocumentRecord"]:
    """Attach each document to its best-matching candidate.

    Strategy (Phase 1):
    1. Candidate ID / name match in source filename.
    2. Email / phone / full name / partial name in extracted text.
    3. If still ambiguous, leave ``candidate=None`` and flag for review.

    Returns the same list with ``candidate`` populated where confident.
    """
    for doc in documents:
        if doc.candidate is not None:
            continue

        text_lower = doc.raw_text.lower()
        stem_lower = Path(doc.source_path).stem.lower()

        best_score = 0.0
        best_candidate: "CandidateRecord | None" = None

        for c in candidates:
            score = _match_score(c, text_lower, stem_lower)
            if score > best_score:
                best_score = score
                best_candidate = c

        if best_candidate:
            doc.candidate = best_candidate
            doc.needs_review = best_score < config.AUTO_ACCEPT_THRESHOLD
            logger.debug(
                "bound %s → %s (confidence=%.2f)",
                Path(doc.source_path).name,
                best_candidate.candidate_name,
                best_score,
            )
        else:
            doc.needs_review = True
            logger.warning("could not bind %s to any candidate", doc.source_path)

    return documents
