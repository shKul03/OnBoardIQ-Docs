"""Stage 3 — segmentation.

Splits a DocumentRecord whose raw_text spans multiple distinct documents
into separate single-document records using keyword-boundary detection on
the ``[PAGE N]`` markers inserted by text_extractor.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from utils.logger import get_logger
from utils.text_utils import dominant_doc_type, split_into_pages

if TYPE_CHECKING:
    from pipeline.orchestrator import DocumentRecord

logger = get_logger(__name__)

# A new segment starts only when the detected type shifts **and** the new page
# has at least this many characters of substantive text.
_MIN_PAGE_CHARS = 15
# Minimum score delta between consecutive dominant types to declare a boundary.
_BOUNDARY_SCORE_THRESHOLD = 0.12


def segment_documents(documents: list["DocumentRecord"]) -> list["DocumentRecord"]:
    """Split multi-document files into one record per detected document.

    Inputs
    ------
    documents
        Records straight from the extractor; each ``raw_text`` may span
        several documents separated by ``[PAGE N]`` markers.

    Outputs
    -------
    list[DocumentRecord]
        One record per detected document.  Single-document inputs pass through
        unchanged (same object, no copy).

    Phase 1
        Keyword-boundary detection on page text.  Each resulting record
        inherits the parent's ``source_path``; ``page_range`` stores which
        pages it covers.
    """
    from pipeline.orchestrator import DocumentRecord  # lazy import

    result: list[DocumentRecord] = []

    for doc in documents:
        if doc.error:
            result.append(doc)
            continue

        pages = split_into_pages(doc.raw_text)

        if not pages:
            result.append(doc)
            continue

        if len(pages) == 1:
            # Single-page document — no need to segment
            doc.page_range = (pages[0][0], pages[0][0])
            doc.segment_id = uuid.uuid4().hex[:8]
            result.append(doc)
            continue

        segments = _detect_segments(pages, doc)
        result.extend(segments)

    return result


# ─────────────────────────────────────────────────────────────────────────────

def _detect_segments(
    pages: list[tuple[int, str]],
    parent: "DocumentRecord",
) -> list["DocumentRecord"]:
    """Walk pages and emit one DocumentRecord per detected document segment."""
    from pipeline.orchestrator import DocumentRecord  # lazy import

    if not pages:
        return [parent]

    # Pre-compute dominant type + score per page
    page_types: list[tuple[str, float]] = [
        dominant_doc_type(text) for _, text in pages
    ]

    # Compute segments: group consecutive pages with the same dominant type
    groups: list[list[int]] = []  # each group = list of page indices
    current_group: list[int] = [0]
    current_type = page_types[0][0]

    for i in range(1, len(pages)):
        ptype, pscore = page_types[i]
        _, cprev_score = page_types[i - 1]
        page_text = pages[i][1]

        # Only split if: type changes AND new page has enough text AND score is meaningful
        if (
            ptype != "Unknown"
            and ptype != current_type
            and len(page_text.strip()) >= _MIN_PAGE_CHARS
            and abs(pscore - cprev_score) >= _BOUNDARY_SCORE_THRESHOLD
        ):
            groups.append(current_group)
            current_group = [i]
            current_type = ptype
        else:
            current_group.append(i)

    groups.append(current_group)

    if len(groups) == 1:
        # No splits detected — return original document
        parent.page_range = (pages[0][0], pages[-1][0])
        parent.segment_id = uuid.uuid4().hex[:8]
        return [parent]

    # Build one DocumentRecord per group
    result: list[DocumentRecord] = []
    for idx, group_indices in enumerate(groups):
        page_nums = [pages[gi][0] for gi in group_indices]
        group_text = "\n".join(
            f"\n[PAGE {pages[gi][0]}]\n{pages[gi][1]}" for gi in group_indices
        )
        if idx == 0:
            # Reuse the parent object for the first segment
            parent.raw_text = group_text
            parent.page_range = (min(page_nums), max(page_nums))
            parent.segment_id = uuid.uuid4().hex[:8]
            result.append(parent)
        else:
            child = DocumentRecord(
                source_path=parent.source_path,
                raw_text=group_text,
                page_range=(min(page_nums), max(page_nums)),
                segment_id=uuid.uuid4().hex[:8],
                error=parent.error,
            )
            result.append(child)

    logger.info(
        "segmented %s → %d segment(s)",
        Path(parent.source_path).name,
        len(result),
    )
    return result
