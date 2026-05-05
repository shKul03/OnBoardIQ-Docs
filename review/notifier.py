"""Phase 3 - outbound webhook notifications.

Fired on key lifecycle events (run completed, review queue grew past
threshold, hard failures). Delivery is best-effort with bounded retries;
failures land in the audit log.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import config
from utils.logger import get_logger

logger = get_logger(__name__)


class NotificationEvent(str, Enum):
    PIPELINE_COMPLETED = "pipeline_completed"
    PIPELINE_FAILED = "pipeline_failed"
    REVIEW_QUEUE_GROWING = "review_queue_growing"
    DOCUMENT_REJECTED = "document_rejected"


@dataclass
class NotificationPayload:
    """Body of an outbound webhook."""

    event: NotificationEvent
    timestamp: datetime
    run_id: str
    summary: dict[str, Any] = field(default_factory=dict)


class Notifier:
    """Webhook dispatcher."""

    def __init__(
        self,
        webhook_url: str | None = None,
        timeout: int = config.WEBHOOK_TIMEOUT,
    ) -> None:
        if not config.ENABLE_WEBHOOKS:
            logger.debug("Notifier instantiated while feature flag is off")
        self.webhook_url: str | None = webhook_url or config.WEBHOOK_URL
        self.timeout = timeout

    def send(self, payload: NotificationPayload) -> bool:
        """POST `payload` as JSON. Returns True on 2xx, False otherwise.

        Phase 3: bounded retry with exponential backoff (e.g. 3 attempts).
        Failures are written to the audit log via `AuditLog.record`.
        """
        # PHASE 3: Implement this in Prompt 3
        raise NotImplementedError("Notifier.send is implemented in Phase 3")
