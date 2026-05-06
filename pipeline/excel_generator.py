"""Stage 7 — final Excel report.

Four sheets:
  Documents    — one row per document with classification details
  Summary      — per-candidate completeness grid
  Needs Review — low-confidence items for human attention
  Decision Log — full DocumentDecision record for every document
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import config
from utils.logger import get_logger

if TYPE_CHECKING:
    from pipeline.orchestrator import CandidateRecord, DocumentDecision, DocumentRecord

logger = get_logger(__name__)

# ── Colours ──────────────────────────────────────────────────────────────────
_HDR_BG = "2E4057"
_HDR_FG = "FFFFFF"
_GREEN_BG = "22c55e"
_GREEN_FG = "FFFFFF"
_RED_BG = "ef4444"
_RED_FG = "FFFFFF"
_ROW_COMPLETE = "f0fdf4"
_ROW_INCOMPLETE = "fef2f2"
_AMBER_BG = "fef9c3"


def write_report(
    *,
    documents: list["DocumentRecord"],
    candidates: list["CandidateRecord"],
    output_folder: Path,
    run_id: str,
) -> Path | None:
    """Write the run-summary Excel and return its path.

    Sheets
    ------
    Documents
        One row per document.
    Summary
        Per-candidate completeness grid against ``config.DOCUMENT_TYPES``.
    Needs Review
        Subset with ``needs_review=True``.
    Decision Log
        Full ``DocumentDecision`` record for every document.

    Phase 1
        openpyxl-backed write.
    """
    try:
        from openpyxl import Workbook
        from openpyxl.styles import (
            Alignment, Font, PatternFill, Border, Side,
        )
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        logger.error("openpyxl not available: %s", exc)
        return None

    if not documents:
        logger.warning("write_report: no documents — skipping Excel output")
        return None

    output_folder.mkdir(parents=True, exist_ok=True)
    out_path = output_folder / f"BGV_Report_{run_id}.xlsx"

    wb = Workbook()
    ws_docs = wb.active
    ws_docs.title = "Documents"
    ws_summary = wb.create_sheet("Summary")
    ws_review = wb.create_sheet("Needs Review")
    ws_decision = wb.create_sheet("Decision Log")

    _write_documents_sheet(ws_docs, documents)
    _write_summary_sheet(ws_summary, documents, candidates)
    _write_review_sheet(ws_review, documents)
    _write_decision_log_sheet(ws_decision, documents)

    wb.save(out_path)
    logger.info("Excel report written → %s", out_path)
    return out_path


# ─────────────────────────────────────────────────────────────────────────────
# Sheet writers
# ─────────────────────────────────────────────────────────────────────────────

def _write_documents_sheet(ws: Any, documents: list["DocumentRecord"]) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    headers = [
        "Candidate ID", "Candidate Name", "Source File",
        "Document Type", "Confidence", "Classifier",
        "Is Duplicate", "Duplicate Of", "Output Path",
        "Needs Review", "Error",
    ]
    _write_header_row(ws, headers)

    for doc in documents:
        cid = doc.candidate.candidate_id if doc.candidate else ""
        cname = doc.candidate.candidate_name if doc.candidate else ""
        ws.append([
            cid,
            cname,
            Path(doc.source_path).name,
            doc.document_type or "",
            round(doc.confidence, 3),
            doc.classifier or "",
            "Yes" if doc.is_duplicate else "No",
            Path(doc.duplicate_of).name if doc.duplicate_of else "",
            doc.output_path or "",
            "Yes" if doc.needs_review else "No",
            doc.error or "",
        ])
        row = ws.max_row
        # Colour-code confidence
        conf_cell = ws.cell(row=row, column=5)
        if doc.confidence >= config.AUTO_ACCEPT_THRESHOLD:
            conf_cell.fill = PatternFill("solid", fgColor="bbf7d0")
        elif doc.confidence >= config.CONFIDENCE_THRESHOLD:
            conf_cell.fill = PatternFill("solid", fgColor=_AMBER_BG)
        else:
            conf_cell.fill = PatternFill("solid", fgColor="fecaca")

        if doc.is_duplicate:
            for col in range(1, len(headers) + 1):
                ws.cell(row=row, column=col).fill = PatternFill("solid", fgColor="f1f5f9")

    _autofit(ws)
    ws.freeze_panes = "A2"


def _write_summary_sheet(
    ws: Any,
    documents: list["DocumentRecord"],
    candidates: list["CandidateRecord"],
) -> None:
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    doc_types = config.DOCUMENT_TYPES
    headers = (
        ["Candidate ID", "Candidate Name"]
        + doc_types
        + ["Overall Status", "Missing Documents", "Found", "Duplicates", "Destination Folder"]
    )
    _write_header_row(ws, headers)

    # Index docs by candidate
    by_candidate: dict[str, list["DocumentRecord"]] = {}
    for doc in documents:
        if doc.candidate:
            by_candidate.setdefault(doc.candidate.candidate_id, []).append(doc)

    totals = {"complete": 0, "incomplete": 0}

    for cand in candidates:
        cid = cand.candidate_id
        cdocs = [d for d in by_candidate.get(cid, []) if not d.is_duplicate]
        found_types = {d.document_type for d in cdocs if d.document_type}

        row_data: list[Any] = [cid, cand.candidate_name]
        for dtype in doc_types:
            row_data.append("✓" if dtype in found_types else "✗")

        missing = [t for t in doc_types if t not in found_types]
        overall = "Complete" if not missing else "Incomplete"
        dupes = sum(1 for d in by_candidate.get(cid, []) if d.is_duplicate)
        dest = _candidate_folder(cdocs)

        row_data += [overall, ", ".join(missing), len(found_types), dupes, dest]
        ws.append(row_data)
        row_idx = ws.max_row

        # Row tint
        row_color = _ROW_COMPLETE if overall == "Complete" else _ROW_INCOMPLETE
        for col in range(1, len(headers) + 1):
            ws.cell(row=row_idx, column=col).fill = PatternFill("solid", fgColor=row_color)

        # Colour type cells
        for col_offset, dtype in enumerate(doc_types):
            col = 3 + col_offset
            cell = ws.cell(row=row_idx, column=col)
            if dtype in found_types:
                cell.fill = PatternFill("solid", fgColor=_GREEN_BG)
                cell.font = Font(color=_GREEN_FG, bold=True)
            else:
                cell.fill = PatternFill("solid", fgColor=_RED_BG)
                cell.font = Font(color=_RED_FG)

        if overall == "Complete":
            totals["complete"] += 1
        else:
            totals["incomplete"] += 1

    # Summary totals row
    ws.append([])
    ws.append([
        "TOTAL", f"{len(candidates)} candidates",
        *[""] * len(doc_types),
        f"Complete: {totals['complete']}",
        f"Incomplete: {totals['incomplete']}",
        "", "", "",
    ])

    _autofit(ws)
    ws.freeze_panes = "A2"


def _write_review_sheet(ws: Any, documents: list["DocumentRecord"]) -> None:
    from openpyxl.styles import PatternFill

    review_docs = [d for d in documents if d.needs_review and not d.is_duplicate]
    headers = [
        "Candidate ID", "Candidate Name", "Source File",
        "Suggested Document Type", "Confidence", "Classifier", "Reason",
    ]
    _write_header_row(ws, headers)

    for doc in review_docs:
        cid = doc.candidate.candidate_id if doc.candidate else "UNMATCHED"
        cname = doc.candidate.candidate_name if doc.candidate else ""
        ws.append([
            cid, cname,
            Path(doc.source_path).name,
            doc.document_type or "Unknown",
            round(doc.confidence, 3),
            doc.classifier or "",
            getattr(doc, "_reasoning", ""),
        ])
        row = ws.max_row
        for col in range(1, len(headers) + 1):
            ws.cell(row=row, column=col).fill = PatternFill("solid", fgColor=_AMBER_BG)

    _autofit(ws)
    ws.freeze_panes = "A2"


def _write_decision_log_sheet(ws: Any, documents: list["DocumentRecord"]) -> None:
    from openpyxl.styles import Font, PatternFill

    headers = [
        "Source File", "Section ID", "Document Type", "Doc Confidence",
        "Extracted Names", "Best Candidate", "Best Score",
        "Second Best Candidate", "Second Best Score",
        "Match Status", "Action", "Remarks",
    ]
    _write_header_row(ws, headers)

    _STATUS_COLORS: dict[str, str] = {
        "matched":          "bbf7d0",   # green
        "needs_review":     _AMBER_BG,  # amber
        "wrong_person":     "fecaca",   # red
        "unknown_document": "fecaca",   # red
        "duplicate":        "f1f5f9",   # slate
        "error":            "fecaca",   # red
    }

    for doc in documents:
        dec = getattr(doc, "decision", None)
        if dec is None:
            # Fallback row for docs that never got a decision object
            ws.append([
                Path(doc.source_path).name,
                getattr(doc, "segment_id", ""),
                doc.document_type or "",
                round(doc.confidence, 3),
                "", "", 0.0, "", 0.0,
                doc.match_status or "",
                "", doc.error or "",
            ])
        else:
            ws.append([
                Path(dec.source_file).name,
                dec.section_id,
                dec.document_type,
                round(dec.document_confidence, 3),
                "; ".join(dec.extracted_names),
                f"{dec.best_candidate_id} – {dec.best_candidate_name}".strip(" –"),
                round(dec.best_score, 3),
                dec.second_best_candidate_id,
                round(dec.second_best_score, 3),
                dec.match_status,
                dec.action,
                dec.remarks,
            ])

        row = ws.max_row
        status = dec.match_status if dec else (doc.match_status or "")
        row_color = _STATUS_COLORS.get(status, "FFFFFF")
        for col in range(1, len(headers) + 1):
            ws.cell(row=row, column=col).fill = PatternFill("solid", fgColor=row_color)

        # Bold + coloured Match Status cell (column 10)
        status_cell = ws.cell(row=row, column=10)
        if status == "matched":
            status_cell.font = Font(color=_GREEN_FG, bold=True)
        elif status in ("wrong_person", "unknown_document", "error"):
            status_cell.font = Font(color=_RED_FG, bold=True)

    _autofit(ws)
    ws.freeze_panes = "A2"


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _write_header_row(ws: Any, headers: list[str]) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill

    ws.append(headers)
    for col, _ in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col)
        cell.font = Font(bold=True, color=_HDR_FG)
        cell.fill = PatternFill("solid", fgColor=_HDR_BG)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 25


def _autofit(ws: Any, min_w: int = 12, max_w: int = 45) -> None:
    from openpyxl.utils import get_column_letter

    for col_cells in ws.columns:
        length = max(
            (len(str(c.value)) if c.value is not None else 0 for c in col_cells),
            default=min_w,
        )
        col_letter = get_column_letter(col_cells[0].column)
        ws.column_dimensions[col_letter].width = max(min_w, min(length + 2, max_w))


def _candidate_folder(docs: list["DocumentRecord"]) -> str:
    for d in docs:
        if d.output_path:
            return str(Path(d.output_path).parent)
    return ""
