"""Phase 3 - human review queue.

Documents whose classification confidence falls below
`config.AUTO_ACCEPT_THRESHOLD` (or that fail any pipeline stage) land here
for a human reviewer to confirm, correct, or reject.

Roles
-----
- "hr_admin"  - can configure queues and override decisions
- "reviewer"  - can claim items, decide, and add notes

Storage
-------
SQLAlchemy against `config.REVIEW_DB_URL` (sqlite by default).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

import config
from utils.logger import get_logger

logger = get_logger(__name__)


class ReviewStatus(str, Enum):
    PENDING = "pending"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    CORRECTED = "corrected"  # reviewer changed the document_type


class Role(str, Enum):
    HR_ADMIN = "hr_admin"
    REVIEWER = "reviewer"


@dataclass
class ReviewItem:
    """One row in the review queue."""

    item_id: str
    candidate_id: str
    candidate_name: str
    source_path: str
    proposed_document_type: str
    confidence: float
    status: ReviewStatus
    created_at: datetime
    decided_at: datetime | None = None
    decided_by: str | None = None
    final_document_type: str | None = None
    reviewer_notes: str | None = None


class ReviewQueue:
    """CRUD facade over the review-queue store.

    The orchestrator calls `enqueue` for any document below the auto-accept
    threshold. The Streamlit reviewer view calls `list_pending`, `claim`,
    and `decide`.
    """

    def __init__(self, db_url: str | None = None) -> None:
        if not config.ENABLE_REVIEW_QUEUE:
            logger.debug("ReviewQueue instantiated while feature flag is off")
        self.db_url: str = db_url or config.REVIEW_DB_URL
        # PHASE 3: create SQLAlchemy engine + session factory here

    # ---- mutating ops ------------------------------------------------------

    def enqueue(
        self,
        *,
        candidate_id: str,
        candidate_name: str,
        source_path: Path | str,
        proposed_document_type: str,
        confidence: float,
    ) -> ReviewItem:
        """Insert a new pending item. Returns the persisted record."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("ReviewQueue.enqueue is implemented in Phase 3")

    def claim(self, item_id: str, reviewer_id: str) -> ReviewItem:
        """Mark `item_id` as IN_REVIEW by `reviewer_id` (with optimistic locking)."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("ReviewQueue.claim is implemented in Phase 3")

    def decide(
        self,
        *,
        item_id: str,
        reviewer_id: str,
        approve: bool,
        final_document_type: str | None = None,
        notes: str | None = None,
    ) -> ReviewItem:
        """Resolve a review item.

        Parameters
        ----------
        approve
            True -> APPROVED (or CORRECTED if `final_document_type` differs
            from the proposal). False -> REJECTED.
        """
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("ReviewQueue.decide is implemented in Phase 3")

    # ---- queries -----------------------------------------------------------

    def list_pending(self, *, limit: int = 50) -> list[ReviewItem]:
        """Return pending items, oldest first."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("ReviewQueue.list_pending is implemented in Phase 3")

    def get(self, item_id: str) -> ReviewItem | None:
        """Fetch one item by id, or None."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("ReviewQueue.get is implemented in Phase 3")

    def stats(self) -> dict[str, Any]:
        """Counts per status for dashboards."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("ReviewQueue.stats is implemented in Phase 3")
