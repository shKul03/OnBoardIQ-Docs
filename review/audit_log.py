"""Phase 3 - tamper-evident audit log.

Every meaningful pipeline decision (classification, dedup-skip, manual
override, retry) emits one record here. Records are append-only and chained
by hash so post-hoc edits are detectable.

Storage: SQLAlchemy against `config.AUDIT_DB_URL`.
Export: CSV / JSONL for compliance reviewers.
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


class AuditEventType(str, Enum):
    DOCUMENT_INGESTED = "document_ingested"
    CLASSIFIED_RULE = "classified_rule"
    CLASSIFIED_AI = "classified_ai"
    DUPLICATE_SKIPPED = "duplicate_skipped"
    REVIEW_ENQUEUED = "review_enqueued"
    REVIEW_DECISION = "review_decision"
    RETRY_ATTEMPTED = "retry_attempted"
    PIPELINE_COMPLETED = "pipeline_completed"
    OVERRIDE_APPLIED = "override_applied"


@dataclass
class AuditRecord:
    """Single audit-log entry."""

    record_id: str
    timestamp: datetime
    event_type: AuditEventType
    actor: str                 # username or "system"
    candidate_id: str | None
    document_path: str | None
    payload: dict[str, Any]
    prev_hash: str | None
    self_hash: str


class AuditLog:
    """Append-only audit-log facade."""

    def __init__(self, db_url: str | None = None) -> None:
        if not config.ENABLE_AUDIT_LOG:
            logger.debug("AuditLog instantiated while feature flag is off")
        self.db_url: str = db_url or config.AUDIT_DB_URL
        # PHASE 3: create SQLAlchemy engine + session factory here

    # ---- writes ------------------------------------------------------------

    def record(
        self,
        *,
        event_type: AuditEventType,
        actor: str = "system",
        candidate_id: str | None = None,
        document_path: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> AuditRecord:
        """Append one event. Computes `self_hash = H(prev_hash || canonical_json(record))`."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("AuditLog.record is implemented in Phase 3")

    # ---- reads / export ----------------------------------------------------

    def query(
        self,
        *,
        candidate_id: str | None = None,
        event_type: AuditEventType | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 500,
    ) -> list[AuditRecord]:
        """Filter records. All filters AND together."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("AuditLog.query is implemented in Phase 3")

    def export(self, destination: Path, *, format: str = "csv") -> Path:
        """Dump the full log to `destination`. `format` in {'csv', 'jsonl'}."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("AuditLog.export is implemented in Phase 3")

    def verify_chain(self) -> bool:
        """Walk the hash chain. Returns True if intact."""
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("AuditLog.verify_chain is implemented in Phase 3")
