"""Stage 5 — deduplication.

Phase 1: SHA-256 byte equality + difflib SequenceMatcher text similarity
         grouped by (candidate_id, document_type).
Phase 2: perceptual image hashing + semantic text similarity (behind flag).
"""
from __future__ import annotations

import hashlib
from difflib import SequenceMatcher
from typing import TYPE_CHECKING

import config
from utils.logger import get_logger
from utils.text_utils import clean_text

if TYPE_CHECKING:
    from pipeline.orchestrator import DocumentRecord
    from integrations.storage_base import StorageBackend

logger = get_logger(__name__)

_TEXT_SIM_THRESHOLD = 0.85   # difflib ratio above which texts are considered duplicate


def deduplicate(
    documents: list["DocumentRecord"],
    *,
    storage: "StorageBackend",
) -> list["DocumentRecord"]:
    """Mark duplicates within each (candidate, document_type) group.

    Sets ``is_duplicate=True`` and ``duplicate_of=<source_path>`` on each
    loser; the list is returned unchanged so the audit trail (Phase 3) can
    see what was skipped.

    Phase 1
        SHA-256 byte equality first; then difflib for text similarity.
    """
    # Group by (candidate_id, document_type)
    from collections import defaultdict
    groups: dict[tuple[str, str], list["DocumentRecord"]] = defaultdict(list)

    for doc in documents:
        if doc.is_duplicate or doc.error:
            continue
        cid = doc.candidate.candidate_id if doc.candidate else "__unmatched__"
        dtype = doc.document_type or "Unknown"
        groups[(cid, dtype)].append(doc)

    for (cid, dtype), group in groups.items():
        if len(group) < 2:
            continue

        # Sort by: highest confidence first, then longest text, then path
        group.sort(
            key=lambda d: (-d.confidence, -len(d.raw_text), d.source_path)
        )

        # Cache byte hashes to avoid re-reading the same file
        hash_cache: dict[str, str] = {}
        kept: list["DocumentRecord"] = []

        for doc in group:
            # Compute SHA-256 (byte-level dedup)
            try:
                data = storage.read_file(doc.source_path)
                h = hashlib.sha256(data).hexdigest()
            except Exception as exc:
                logger.warning("cannot hash %s: %s", doc.source_path, exc)
                h = ""
                data = b""

            # Check byte-identical against already-kept docs
            duplicate_of: str | None = None
            for kept_doc in kept:
                kept_hash = hash_cache.get(kept_doc.source_path, "")
                if h and h == kept_hash:
                    duplicate_of = kept_doc.source_path
                    break
                # Text similarity fallback
                if _byte_duplicate(hash_cache.get(doc.source_path, ""), kept_hash):
                    duplicate_of = kept_doc.source_path
                    break
                if _text_similar(doc.raw_text, kept_doc.raw_text):
                    duplicate_of = kept_doc.source_path
                    break

            if duplicate_of:
                doc.is_duplicate = True
                doc.duplicate_of = duplicate_of
                logger.info(
                    "DUPLICATE %s → kept=%s (cid=%s type=%s)",
                    doc.source_path, duplicate_of, cid, dtype,
                )
            else:
                hash_cache[doc.source_path] = h
                kept.append(doc)

    dupes = sum(1 for d in documents if d.is_duplicate)
    logger.info("deduplication: %d duplicate(s) found across %d documents", dupes, len(documents))
    return documents


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _byte_duplicate(hash_a: str, hash_b: str) -> bool:
    """SHA-256 equality check."""
    if not hash_a or not hash_b:
        return False
    return hash_a == hash_b


def _text_similar(a: str, b: str) -> bool:
    """difflib SequenceMatcher similarity above threshold."""
    a_clean = clean_text(a)[:2000]
    b_clean = clean_text(b)[:2000]
    if not a_clean or not b_clean:
        return False
    ratio = SequenceMatcher(None, a_clean, b_clean).ratio()
    return ratio >= _TEXT_SIM_THRESHOLD


def _perceptual_duplicate(a_bytes: bytes, b_bytes: bytes) -> bool:
    """Phase 2 — imagehash phash within ``config.PERCEPTUAL_HASH_THRESHOLD``."""
    if not config.ENABLE_ADVANCED_DEDUP:
        return False
    # PHASE 2: Implement this in Prompt 2
    raise NotImplementedError("Perceptual hashing arrives in Phase 2")


def _semantic_duplicate(a_text: str, b_text: str) -> bool:
    """Phase 2 — sentence-transformer cosine similarity."""
    if not config.ENABLE_ADVANCED_DEDUP:
        return False
    # PHASE 2: Implement this in Prompt 2
    raise NotImplementedError("Semantic dedup arrives in Phase 2")
