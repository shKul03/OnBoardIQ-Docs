"""Top-level pipeline runner.

IMPORTANT: dataclasses are defined BEFORE stage-module imports so that stage
modules can safely do lazy imports of these types without circular-import
failures.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import config
from utils.logger import get_logger

logger = get_logger(__name__)


# =============================================================================
# Cross-stage data types  (defined first — stage modules lazy-import from here)
# =============================================================================

@dataclass
class CandidateRecord:
    """One row from the candidate roster Excel."""

    candidate_id: str
    candidate_name: str
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class DocumentRecord:
    """One physical (or segmented) document, carried through the pipeline."""

    source_path: str
    candidate: CandidateRecord | None = None
    raw_text: str = ""
    document_type: str | None = None
    confidence: float = 0.0
    classifier: str | None = None       # "rule" | "ai"
    is_duplicate: bool = False
    duplicate_of: str | None = None
    output_path: str | None = None
    needs_review: bool = False
    error: str | None = None
    page_range: tuple[int, int] | None = None   # set by segmenter
    segment_id: str = ""                         # set by segmenter


@dataclass
class RunResult:
    """Returned by ``run_pipeline`` and consumed by the UI."""

    run_id: str
    started_at: datetime
    finished_at: datetime | None
    candidates: list[CandidateRecord]
    documents: list[DocumentRecord]
    excel_report_path: str | None
    metrics: dict[str, Any] = field(default_factory=dict)


# =============================================================================
# Stage-module imports  (AFTER dataclass definitions)
# =============================================================================

from integrations.local_storage import LocalStorage        # noqa: E402
from integrations.storage_base import StorageBackend       # noqa: E402
from pipeline import (                                      # noqa: E402
    ai_classifier,
    deduplicator,
    excel_generator,
    file_organizer,
    input_loader,
    rule_engine,
    segmenter,
    text_extractor,
)


# =============================================================================
# Public entry point
# =============================================================================

def run_pipeline(
    *,
    candidate_excel: Path,
    documents_folder: Path,
    output_folder: Path,
    storage: StorageBackend | None = None,
    model_override: str | None = None,
    selected_doc_types: list[str] | None = None,
    progress_callback: Any | None = None,
) -> RunResult:
    """Run the full BGV pipeline end-to-end.

    Parameters
    ----------
    candidate_excel
        Path to the input candidate roster (xlsx).
    documents_folder
        Folder containing the heap of unsorted candidate documents.
    output_folder
        Where renamed, organised outputs are written.
    storage
        Storage backend. Defaults to ``LocalStorage``.  Phase 2 may pass
        ``GoogleDriveStorage``.
    model_override
        Optional Ollama model name override.
    selected_doc_types
        Subset of ``config.DOCUMENT_TYPES`` the user expects in this batch.
        Defaults to all types.
    progress_callback
        Optional ``callable(step: int, total: int, message: str)`` for UI
        progress updates.
    """
    run_id = uuid4().hex[:12]
    started_at = datetime.utcnow()
    logger.info("=== run %s started ===", run_id)

    storage = storage or LocalStorage(root=documents_folder.parent)
    model = model_override or config.DEFAULT_MODEL

    def _progress(step: int, total: int, msg: str) -> None:
        logger.info("[%d/%d] %s", step, total, msg)
        if progress_callback:
            progress_callback(step, total, msg)

    # 1. Load candidates -------------------------------------------------------
    _progress(1, 7, "Loading candidate roster…")
    candidates = input_loader.load_candidates(candidate_excel)

    # 2. Discover source files -------------------------------------------------
    _progress(2, 7, "Scanning source folder…")
    file_paths = storage.list_files(str(documents_folder.as_posix()))
    logger.info("found %d supported file(s)", len(file_paths))

    # 3. Extract text ----------------------------------------------------------
    _progress(3, 7, f"Extracting text from {len(file_paths)} file(s)…")
    raw_documents: list[DocumentRecord] = []
    for fp in file_paths:
        text = text_extractor.extract_text(fp, storage=storage)
        doc = DocumentRecord(source_path=fp, raw_text=text)
        if not text or text.startswith("\n[PAGE 1]\n[EXTRACTION ERROR"):
            doc.error = "extraction_failed"
        raw_documents.append(doc)

    # 4. Segment multi-doc files -----------------------------------------------
    _progress(4, 7, "Segmenting documents…")
    documents = segmenter.segment_documents(raw_documents)

    # 5. Classify --------------------------------------------------------------
    _progress(5, 7, f"Classifying {len(documents)} segment(s)…")
    doc_types = selected_doc_types or config.DOCUMENT_TYPES

    for doc in documents:
        if doc.error:
            doc.document_type = "Unknown"
            doc.confidence = 0.0
            doc.needs_review = True
            continue

        # Rule-based first
        rule_decision = rule_engine.classify(doc.raw_text)

        if rule_decision.confidence >= config.AUTO_ACCEPT_THRESHOLD:
            doc.document_type = rule_decision.document_type
            doc.confidence = rule_decision.confidence
            doc.classifier = "rule"
        else:
            # AI fallback
            ai_decision = ai_classifier.classify_document(
                doc.raw_text, model=model
            )
            # Take the higher-confidence result
            if ai_decision.confidence > rule_decision.confidence:
                doc.document_type = ai_decision.document_type
                doc.confidence = ai_decision.confidence
                doc.classifier = "ai"
                # Store reasoning for the review sheet
                doc.__dict__["_reasoning"] = ai_decision.reasoning
            else:
                doc.document_type = rule_decision.document_type
                doc.confidence = rule_decision.confidence
                doc.classifier = "rule"

        doc.needs_review = doc.confidence < config.AUTO_ACCEPT_THRESHOLD

    # 6. Bind to candidates ----------------------------------------------------
    documents = input_loader.bind_to_candidates(documents, candidates)

    # 7. Deduplicate -----------------------------------------------------------
    documents = deduplicator.deduplicate(documents, storage=storage)

    # 8. Organise --------------------------------------------------------------
    _progress(6, 7, "Organising files…")
    documents = file_organizer.organize(
        documents,
        storage=storage,
        output_folder=str(output_folder.as_posix()),
    )

    # 9. Phase-3 hooks (no-op until flags flip) --------------------------------
    if config.ENABLE_REVIEW_QUEUE:
        _enqueue_uncertain(documents, run_id=run_id)
    if config.ENABLE_AUDIT_LOG:
        _audit_run(documents, run_id=run_id)

    # 10. Excel report ---------------------------------------------------------
    _progress(7, 7, "Generating Excel report…")
    report_path = excel_generator.write_report(
        documents=documents,
        candidates=candidates,
        output_folder=output_folder,
        run_id=run_id,
    )

    finished_at = datetime.utcnow()
    metrics = _summarize(documents)

    if config.ENABLE_WEBHOOKS:
        _notify_completed_run(run_id, metrics)

    logger.info(
        "=== run %s finished in %.1fs | %s ===",
        run_id,
        (finished_at - started_at).total_seconds(),
        metrics,
    )

    return RunResult(
        run_id=run_id,
        started_at=started_at,
        finished_at=finished_at,
        candidates=candidates,
        documents=documents,
        excel_report_path=str(report_path) if report_path else None,
        metrics=metrics,
    )


# =============================================================================
# Phase-3 hook stubs
# =============================================================================

def _enqueue_uncertain(documents: list[DocumentRecord], *, run_id: str) -> None:
    from review.review_queue import ReviewQueue
    queue = ReviewQueue()
    for doc in documents:
        if not doc.needs_review or doc.candidate is None:
            continue
        queue.enqueue(
            candidate_id=doc.candidate.candidate_id,
            candidate_name=doc.candidate.candidate_name,
            source_path=doc.source_path,
            proposed_document_type=doc.document_type or "Unknown",
            confidence=doc.confidence,
        )


def _audit_run(documents: list[DocumentRecord], *, run_id: str) -> None:
    from review.audit_log import AuditLog, AuditEventType
    log = AuditLog()
    for doc in documents:
        log.record(
            event_type=AuditEventType.DOCUMENT_INGESTED,
            candidate_id=doc.candidate.candidate_id if doc.candidate else None,
            document_path=doc.source_path,
            payload={
                "run_id": run_id,
                "document_type": doc.document_type,
                "confidence": doc.confidence,
                "classifier": doc.classifier,
                "is_duplicate": doc.is_duplicate,
            },
        )


def _notify_completed_run(run_id: str, metrics: dict[str, Any]) -> None:
    from review.notifier import Notifier, NotificationEvent, NotificationPayload
    Notifier().send(
        NotificationPayload(
            event=NotificationEvent.PIPELINE_COMPLETED,
            timestamp=datetime.utcnow(),
            run_id=run_id,
            summary=metrics,
        )
    )


# =============================================================================
# Helpers
# =============================================================================

def _summarize(documents: list[DocumentRecord]) -> dict[str, Any]:
    total = len(documents)
    dupes = sum(1 for d in documents if d.is_duplicate)
    review = sum(1 for d in documents if d.needs_review and not d.is_duplicate)
    unmatched = sum(1 for d in documents if d.candidate is None and not d.is_duplicate)
    errors = sum(1 for d in documents if d.error)
    by_type: dict[str, int] = {}
    for d in documents:
        if not d.is_duplicate:
            key = d.document_type or "Unknown"
            by_type[key] = by_type.get(key, 0) + 1
    return {
        "total_documents": total,
        "unique_documents": total - dupes,
        "duplicates": dupes,
        "needs_review": review,
        "unmatched": unmatched,
        "errors": errors,
        "by_document_type": by_type,
    }
