"""Top-level pipeline runner.

IMPORTANT: dataclasses are defined BEFORE stage-module imports so that stage
modules can safely do lazy imports of these types without circular-import
failures.

Phase 1 (document-centric refactor):
  The pipeline now iterates documents, scores each one against ALL candidates
  simultaneously, and assigns exactly one decision per document.  No document
  is ever assigned inside a candidate loop.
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
class DocumentDecision:
    """Full decision record for one document segment.

    Produced by the document-centric matching loop and stored on the
    corresponding ``DocumentRecord`` for downstream routing and reporting.
    """

    source_file: str
    section_id: str
    document_type: str
    document_confidence: float
    extracted_names: list[str]
    extracted_ids: list[str]
    extracted_email: str | None
    extracted_phone: str | None
    best_candidate_id: str
    best_candidate_name: str
    best_score: float
    second_best_candidate_id: str
    second_best_score: float
    match_status: str   # matched / needs_review / wrong_person /
                        # unknown_document / duplicate / error
    action: str         # save_to_candidate_folder / send_to_review /
                        # save_to_wrong_person / save_to_unknown /
                        # save_to_duplicates / log_error
    remarks: str        # human-readable explanation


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
    match_status: str = ""                       # mirrors DocumentDecision.match_status
    decision: DocumentDecision | None = None     # full decision record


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
    excel_generator,
    file_organizer,
    input_loader,
    rule_engine,
    segmenter,
    text_extractor,
)


# =============================================================================
# Public entry point  (signature unchanged)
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
    doc_types = selected_doc_types or config.DOCUMENT_TYPES

    def _progress(step: int, total: int, msg: str) -> None:
        logger.info("[%d/%d] %s", step, total, msg)
        if progress_callback:
            progress_callback(step, total, msg)

    # 1. Load candidates ───────────────────────────────────────────────────────
    _progress(1, 7, "Loading candidate roster…")
    candidates = input_loader.load_candidates(candidate_excel)
    cand_lookup: dict[str, CandidateRecord] = {c.candidate_id: c for c in candidates}

    # Build lightweight dicts for rule_engine (avoids circular import there)
    cands_dicts: list[dict[str, Any]] = [
        {
            "candidate_id": c.candidate_id,
            "candidate_name": c.candidate_name,
            "email": c.extra.get("email", ""),
            "phone": c.extra.get("phone", ""),
        }
        for c in candidates
    ]

    # 2. Discover source files ─────────────────────────────────────────────────
    _progress(2, 7, "Scanning source folder…")
    file_paths = storage.list_files(str(documents_folder.as_posix()))
    logger.info("found %d supported file(s)", len(file_paths))

    # 3. Extract text ──────────────────────────────────────────────────────────
    _progress(3, 7, f"Extracting text from {len(file_paths)} file(s)…")
    raw_documents: list[DocumentRecord] = []
    for fp in file_paths:
        text = text_extractor.extract_text(fp, storage=storage)
        doc = DocumentRecord(source_path=fp, raw_text=text)
        if not text or text.startswith("\n[PAGE 1]\n[EXTRACTION ERROR"):
            doc.error = "extraction_failed"
        raw_documents.append(doc)

    # 4. Segment multi-doc files ───────────────────────────────────────────────
    _progress(4, 7, "Segmenting documents…")
    documents = segmenter.segment_documents(raw_documents)

    # 5. Document-centric classify + score + decide ────────────────────────────
    _progress(5, 7, f"Classifying and matching {len(documents)} segment(s)…")

    # Track (candidate_id, doc_type) pairs that already have a "matched" decision
    # so subsequent identical pairs are flagged as duplicates.
    matched_set: set[tuple[str, str]] = set()

    for doc in documents:
        # ── Error path ──────────────────────────────────────────────────────
        if doc.error:
            decision = DocumentDecision(
                source_file=doc.source_path,
                section_id=doc.segment_id,
                document_type="Unknown",
                document_confidence=0.0,
                extracted_names=[],
                extracted_ids=[],
                extracted_email=None,
                extracted_phone=None,
                best_candidate_id="",
                best_candidate_name="",
                best_score=0.0,
                second_best_candidate_id="",
                second_best_score=0.0,
                match_status="error",
                action="log_error",
                remarks=f"Extraction failed: {doc.error}",
            )
            _apply_decision(doc, decision, cand_lookup)
            continue

        # ── i. Extract identity fields ───────────────────────────────────────
        fields = rule_engine.extract_identity_fields(doc.raw_text)

        # ── ii. Classify document type (rule → AI fallback) ─────────────────
        rule_decision = rule_engine.classify(doc.raw_text)

        if rule_decision.confidence >= config.AUTO_ACCEPT_THRESHOLD:
            doc.document_type = rule_decision.document_type
            doc.confidence = rule_decision.confidence
            doc.classifier = "rule"
        else:
            ai_decision = ai_classifier.classify_document(
                doc.raw_text, model=model
            )
            if ai_decision.confidence > rule_decision.confidence:
                doc.document_type = ai_decision.document_type
                doc.confidence = ai_decision.confidence
                doc.classifier = "ai"
                doc.__dict__["_reasoning"] = ai_decision.reasoning
            else:
                doc.document_type = rule_decision.document_type
                doc.confidence = rule_decision.confidence
                doc.classifier = "rule"

        # ── iv. Score document against ALL candidates (single pass) ──────────
        scores = rule_engine.score_document_against_all_candidates(
            doc.raw_text, cands_dicts
        )

        # ── v. Decide best match ─────────────────────────────────────────────
        match_result = rule_engine.decide_best_match(
            scores,
            document_type=doc.document_type or "Unknown",
            document_confidence=doc.confidence,
            extracted_names=fields["names"],
        )

        # ── vii. Inline duplicate detection ──────────────────────────────────
        # Phase 2: when ENABLE_ADVANCED_DEDUP is True, add perceptual / semantic
        # duplicate detection here as an additional layer.
        status = match_result["match_status"]
        best_cid = match_result["best_candidate_id"]
        dtype = doc.document_type or "Unknown"
        action = match_result["action"]
        remarks = match_result["remarks"]

        if status == "matched":
            key = (best_cid, dtype)
            if key in matched_set:
                status = "duplicate"
                action = "save_to_duplicates"
                remarks = (
                    f"Duplicate: {dtype} already matched to candidate {best_cid}. "
                    f"Original remarks: {remarks}"
                )
            else:
                matched_set.add(key)

        # ── vi. Build DocumentDecision ───────────────────────────────────────
        decision = DocumentDecision(
            source_file=doc.source_path,
            section_id=doc.segment_id,
            document_type=dtype,
            document_confidence=doc.confidence,
            extracted_names=fields["names"],
            extracted_ids=fields["ids"],
            extracted_email=fields["email"],
            extracted_phone=fields["phone"],
            best_candidate_id=match_result["best_candidate_id"],
            best_candidate_name=match_result["best_candidate_name"],
            best_score=match_result["best_score"],
            second_best_candidate_id=match_result["second_best_candidate_id"],
            second_best_score=match_result["second_best_score"],
            match_status=status,
            action=action,
            remarks=remarks,
        )

        _apply_decision(doc, decision, cand_lookup)

    # 6. Organise files ────────────────────────────────────────────────────────
    _progress(6, 7, "Organising files…")
    documents = file_organizer.organize(
        documents,
        storage=storage,
        output_folder=str(output_folder.as_posix()),
    )

    # 7. Phase-3 hooks (no-op until flags flip) ────────────────────────────────
    if config.ENABLE_REVIEW_QUEUE:
        _enqueue_uncertain(documents, run_id=run_id)
    if config.ENABLE_AUDIT_LOG:
        _audit_run(documents, run_id=run_id)

    # 8. Excel report ──────────────────────────────────────────────────────────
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
# Internal helpers
# =============================================================================

def _apply_decision(
    doc: DocumentRecord,
    decision: DocumentDecision,
    cand_lookup: dict[str, CandidateRecord],
) -> None:
    """Write decision fields back onto DocumentRecord for downstream stages."""
    doc.decision = decision
    doc.match_status = decision.match_status
    doc.document_type = decision.document_type
    doc.confidence = decision.document_confidence

    # Backward-compatible fields still used by existing sheet writers
    doc.is_duplicate = decision.match_status == "duplicate"
    doc.needs_review = decision.match_status in (
        "needs_review", "wrong_person", "unknown_document"
    )

    # Bind candidate only for statuses where assignment makes sense
    if decision.match_status in ("matched", "needs_review") and decision.best_candidate_id:
        doc.candidate = cand_lookup.get(decision.best_candidate_id)
    else:
        doc.candidate = None


# =============================================================================
# Phase-3 hook stubs  (preserved exactly)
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
                "match_status": doc.match_status,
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
# Metrics helper
# =============================================================================

def _summarize(documents: list[DocumentRecord]) -> dict[str, Any]:
    total = len(documents)
    by_status: dict[str, int] = {}
    by_type: dict[str, int] = {}

    for d in documents:
        s = d.match_status or "unknown"
        by_status[s] = by_status.get(s, 0) + 1
        if s not in ("duplicate", "error"):
            key = d.document_type or "Unknown"
            by_type[key] = by_type.get(key, 0) + 1

    return {
        "total_documents": total,
        "matched": by_status.get("matched", 0),
        "needs_review": by_status.get("needs_review", 0),
        "wrong_person": by_status.get("wrong_person", 0),
        "unknown_document": by_status.get("unknown_document", 0),
        "duplicates": by_status.get("duplicate", 0),
        "errors": by_status.get("error", 0),
        "unique_documents": total - by_status.get("duplicate", 0),
        # legacy keys kept for app.py metrics display
        "unmatched": by_status.get("wrong_person", 0) + by_status.get("unknown_document", 0),
        "by_document_type": by_type,
        "by_match_status": by_status,
    }
