"""Streamlit entry point — BGV Document Processor (Phase 1 PoC).

7-step progressive UI:
  1. Upload Candidate Excel
  2. Select Required Documents
  3. Source Folder
  4. Destination Folder
  5. Run Processing
  6. Review Uncertain Matches
  7. Download Report
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import streamlit as st

import config
from utils.logger import get_logger

logger = get_logger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────
_STEPS = [
    "Upload Roster",
    "Select Documents",
    "Source Folder",
    "Destination Folder",
    "Run Pipeline",
    "Review",
    "Download",
]
_STEP_KEYS = [
    "roster_done",
    "doctypes_done",
    "source_done",
    "dest_done",
    "pipeline_done",
    "review_done",
    "download_done",
]


# ── Page setup ────────────────────────────────────────────────────────────────

def _setup_page() -> None:
    st.set_page_config(
        page_title="BGV Document Processor",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&display=swap');

        html, body, [class*="css"] {
            font-family: 'IBM Plex Mono', monospace !important;
            background-color: #0f1117;
            color: #e2e8f0;
        }
        section[data-testid="stSidebar"] {
            background-color: #1a1f2e !important;
        }
        h1, h2, h3, h4 { color: #00d4aa !important; }
        .stButton > button {
            background-color: #00d4aa;
            color: #0f1117;
            font-weight: 600;
            border-radius: 6px;
            border: none;
        }
        .stButton > button:hover { background-color: #00b8924; }
        .metric-card {
            background: #1e2535;
            border-radius: 10px;
            padding: 16px;
            text-align: center;
        }
        .tag {
            display: inline-block;
            padding: 2px 10px;
            border-radius: 12px;
            background: #1e3a5f;
            color: #7dd3fc;
            font-size: 0.78em;
            margin: 2px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ── Sidebar ───────────────────────────────────────────────────────────────────

def _render_sidebar() -> str:
    """Render sidebar and return the selected Ollama model name."""
    with st.sidebar:
        st.markdown("## BGV Processor")
        st.markdown(
            "<span style='background:#1e3a5f;padding:3px 10px;"
            "border-radius:12px;font-size:0.75em;color:#7dd3fc'>"
            "Phase 1 — PoC</span>",
            unsafe_allow_html=True,
        )
        st.divider()

        # ── Step progress ──────────────────────────────────────────
        st.markdown("**Progress**")
        for i, (step_name, key) in enumerate(zip(_STEPS, _STEP_KEYS), start=1):
            done = st.session_state.get(key, False)
            icon = "✅" if done else ("▶" if _is_current_step(i) else "○")
            color = "#00d4aa" if done else ("#f59e0b" if _is_current_step(i) else "#64748b")
            st.markdown(
                f"<span style='color:{color}'>{icon} {i}. {step_name}</span>",
                unsafe_allow_html=True,
            )

        st.divider()

        # ── Ollama status ──────────────────────────────────────────
        st.markdown("**Ollama Status**")
        if st.button("Refresh", key="refresh_ollama"):
            st.session_state["ollama_healthy"] = _check_ollama()
        healthy = st.session_state.get("ollama_healthy", None)
        if healthy is None:
            healthy = _check_ollama()
            st.session_state["ollama_healthy"] = healthy
        if healthy:
            st.markdown(
                "<span style='color:#22c55e'>● Connected</span>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                "<span style='color:#ef4444'>● Unreachable — start Ollama first</span>",
                unsafe_allow_html=True,
            )

        st.divider()

        # ── Model selector ─────────────────────────────────────────
        st.markdown("**Ollama Model**")
        available = _get_available_models()
        if not available:
            available = [config.DEFAULT_MODEL] + config.FALLBACK_MODELS
        default_idx = available.index(config.DEFAULT_MODEL) if config.DEFAULT_MODEL in available else 0
        model = st.selectbox("", available, index=default_idx, label_visibility="collapsed")

        st.divider()
        st.caption(f"Output dir: `{config.OUTPUT_DIR}`")

    return model  # type: ignore[return-value]


def _is_current_step(step_num: int) -> bool:
    completed = sum(1 for k in _STEP_KEYS if st.session_state.get(k, False))
    return step_num == completed + 1


def _check_ollama() -> bool:
    try:
        from pipeline.ai_classifier import health_check
        return health_check()
    except Exception:
        return False


def _get_available_models() -> list[str]:
    """Fetch installed Ollama models via /api/tags."""
    try:
        import requests
        resp = requests.get(f"{config.OLLAMA_BASE_URL}/api/tags", timeout=3)
        if resp.status_code == 200:
            models = [m["name"] for m in resp.json().get("models", [])]
            return models if models else []
    except Exception:
        pass
    return []


# ── Step 1: Upload Roster ─────────────────────────────────────────────────────

def step_1_upload_roster() -> None:
    st.header("1 · Upload Candidate Roster")
    uploaded = st.file_uploader(
        "Candidate Excel (.xlsx)",
        type=["xlsx"],
        key="roster_upload",
    )
    if uploaded is None:
        st.info("Upload the candidate roster to begin.")
        return

    # Save to a temp file (Streamlit uploads are in-memory)
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
    tmp.write(uploaded.read())
    tmp.flush()
    roster_path = Path(tmp.name)

    try:
        from pipeline.input_loader import load_candidates
        candidates = load_candidates(roster_path)
    except ValueError as exc:
        st.error(f"Invalid roster: {exc}")
        return

    st.session_state["roster_path"] = str(roster_path)
    st.session_state["candidates"] = candidates
    st.session_state["roster_done"] = True

    import pandas as pd
    df = pd.read_excel(roster_path, dtype=str).head()
    st.success(f"Loaded **{len(candidates)}** candidate(s)")
    st.dataframe(df, use_container_width=True)

    # Candidate count badge
    st.markdown(
        f"<div class='tag'>{len(candidates)} candidates found</div>",
        unsafe_allow_html=True,
    )


# ── Step 2: Select Document Types ────────────────────────────────────────────

def step_2_select_documents() -> None:
    st.header("2 · Select Required Document Types")

    if "custom_types" not in st.session_state:
        st.session_state["custom_types"] = []

    all_types = config.DOCUMENT_TYPES + st.session_state["custom_types"]

    selected = st.multiselect(
        "Required document types for this batch",
        options=all_types,
        default=config.DOCUMENT_TYPES,
        key="selected_doc_types_widget",
    )

    # Add custom type
    col_input, col_btn = st.columns([4, 1])
    with col_input:
        new_type = st.text_input("Add custom type", key="new_doc_type", label_visibility="collapsed", placeholder="Custom type…")
    with col_btn:
        if st.button("Add") and new_type.strip():
            st.session_state["custom_types"].append(new_type.strip())
            st.rerun()

    # Show selected as tags
    if selected:
        tags_html = "".join(f"<span class='tag'>{t}</span>" for t in selected)
        st.markdown(tags_html, unsafe_allow_html=True)

        st.session_state["selected_doc_types"] = selected
        st.session_state["doctypes_done"] = True
    else:
        st.warning("Select at least one document type.")


# ── Step 3: Source Folder ─────────────────────────────────────────────────────

def step_3_source_folder() -> None:
    st.header("3 · Source Documents Folder")

    default = str(config.INPUT_DIR)
    folder = st.text_input("Path to the folder containing candidate documents", value=default)

    if not folder:
        return

    p = Path(folder)
    if not p.exists():
        st.error(f"Folder not found: `{folder}`")
        return

    # Count supported files
    from utils.file_utils import iter_supported
    files = list(iter_supported(p))
    if not files:
        st.warning("No supported files found (.pdf, .jpg, .jpeg, .png, .docx).")
        return

    # Breakdown by extension
    from collections import Counter
    ext_counts = Counter(Path(f).suffix.lower() for f in files)
    cols = st.columns(len(ext_counts) + 1)
    cols[0].metric("Total files", len(files))
    for i, (ext, cnt) in enumerate(sorted(ext_counts.items()), start=1):
        cols[i].metric(ext.upper(), cnt)

    st.session_state["source_folder"] = folder
    st.session_state["source_done"] = True


# ── Step 4: Destination Folder ────────────────────────────────────────────────

def step_4_destination_folder() -> None:
    st.header("4 · Destination Folder")

    source = st.session_state.get("source_folder", "")
    auto_suggest = str(Path(source).parent / "BGV_Output") if source else str(config.OUTPUT_DIR)

    dest = st.text_input("Output folder path", value=auto_suggest)

    if dest:
        # Rough disk estimate: source size × 1.2
        try:
            src_size = sum(
                Path(f).stat().st_size
                for f in Path(source).rglob("*")
                if Path(f).is_file()
            )
            estimated_mb = round(src_size * 1.2 / (1024 * 1024), 1)
            st.caption(f"Estimated disk usage: ~{estimated_mb} MB")
        except Exception:
            pass

        st.session_state["dest_folder"] = dest
        st.session_state["dest_done"] = True


# ── Step 5: Run Processing ────────────────────────────────────────────────────

def step_5_run_processing(model: str) -> None:
    st.header("5 · Run Processing")

    # Pre-flight checks
    col_a, col_b, col_c = st.columns(3)
    healthy = st.session_state.get("ollama_healthy", False)
    col_a.metric("Ollama", "✅ Online" if healthy else "❌ Offline")
    col_b.metric("Candidates", len(st.session_state.get("candidates", [])))
    col_c.metric("Model", model)

    if not healthy:
        st.warning("Ollama is unreachable.  The pipeline will use rule-based classification only.")

    if st.button("▶  Start Processing", type="primary", key="run_btn"):
        _execute_pipeline(model)


def _execute_pipeline(model: str) -> None:
    from pipeline.orchestrator import run_pipeline

    roster = Path(st.session_state["roster_path"])
    source = Path(st.session_state["source_folder"])
    dest = Path(st.session_state["dest_folder"])
    doc_types = st.session_state.get("selected_doc_types", config.DOCUMENT_TYPES)

    progress_bar = st.progress(0)
    status_area = st.empty()

    def _cb(step: int, total: int, msg: str) -> None:
        progress_bar.progress(step / total)
        status_area.info(f"[{step}/{total}] {msg}")

    try:
        with st.spinner("Running pipeline…"):
            result = run_pipeline(
                candidate_excel=roster,
                documents_folder=source,
                output_folder=dest,
                model_override=model,
                selected_doc_types=doc_types,
                progress_callback=_cb,
            )
    except Exception as exc:
        st.error(f"Pipeline error: {exc}")
        logger.exception("Pipeline failed")
        return

    st.session_state["pipeline_result"] = result
    st.session_state["pipeline_done"] = True
    progress_bar.progress(1.0)
    status_area.success("Processing complete!")

    # Summary metrics
    m = result.metrics
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Files processed", m.get("total_documents", 0))
    c2.metric("Matched", m.get("unique_documents", 0) - m.get("unmatched", 0))
    c3.metric("Unmatched", m.get("unmatched", 0))
    c4.metric("Duplicates", m.get("duplicates", 0))


# ── Step 6: Review Uncertain Matches ─────────────────────────────────────────

def step_6_review_uncertain() -> None:
    result = st.session_state.get("pipeline_result")
    if result is None:
        return

    low_conf = [
        d for d in result.documents
        if d.needs_review and not d.is_duplicate and d.candidate
    ]
    if not low_conf:
        st.session_state["review_done"] = True
        return

    st.header(f"6 · Review Uncertain Matches ({len(low_conf)} item(s))")

    if "review_decisions" not in st.session_state:
        st.session_state["review_decisions"] = {}

    if st.button("Accept All", key="accept_all"):
        for doc in low_conf:
            st.session_state["review_decisions"][doc.source_path] = {
                "action": "accept",
                "document_type": doc.document_type,
                "candidate_id": doc.candidate.candidate_id if doc.candidate else "",
            }
        st.session_state["review_done"] = True
        st.rerun()

    import pandas as pd

    rows = []
    for doc in low_conf:
        rows.append({
            "source_path": doc.source_path,
            "File": Path(doc.source_path).name,
            "Page Range": f"{doc.page_range[0]}–{doc.page_range[1]}" if doc.page_range else "—",
            "Suggested Candidate": f"{doc.candidate.candidate_name if doc.candidate else 'UNMATCHED'} ({doc.confidence:.0%})",
            "Suggested Doc Type": f"{doc.document_type or 'Unknown'} ({doc.confidence:.0%})",
            "Decision": st.session_state["review_decisions"].get(doc.source_path, {}).get("action", "pending"),
        })

    df = pd.DataFrame(rows).drop(columns=["source_path"])
    st.dataframe(df, use_container_width=True)

    # Per-row override using expanders
    candidates = result.candidates
    for doc in low_conf:
        src = doc.source_path
        decision = st.session_state["review_decisions"].get(src, {})

        with st.expander(f"📄 {Path(src).name}", expanded=False):
            col_a, col_b, col_c = st.columns([2, 2, 1])
            c_names = [c.candidate_name for c in candidates]
            c_ids = [c.candidate_id for c in candidates]
            cur_name = doc.candidate.candidate_name if doc.candidate else (c_names[0] if c_names else "")
            sel_cand = col_a.selectbox(
                "Candidate", c_names,
                index=c_names.index(cur_name) if cur_name in c_names else 0,
                key=f"cand_{src}",
            )
            sel_type = col_b.selectbox(
                "Document Type", config.DOCUMENT_TYPES,
                index=config.DOCUMENT_TYPES.index(doc.document_type) if doc.document_type in config.DOCUMENT_TYPES else 0,
                key=f"type_{src}",
            )
            if col_c.button("Apply", key=f"apply_{src}"):
                st.session_state["review_decisions"][src] = {
                    "action": "override",
                    "candidate_id": c_ids[c_names.index(sel_cand)],
                    "document_type": sel_type,
                }
                st.rerun()

    if st.button("Apply All Decisions", key="apply_decisions"):
        _apply_review_decisions(result)
        st.session_state["review_done"] = True
        st.success("Decisions applied.")
        st.rerun()


def _apply_review_decisions(result: Any) -> None:
    """Re-run file_organizer for documents whose decision changed."""
    from pipeline.orchestrator import CandidateRecord
    from integrations.local_storage import LocalStorage
    from pipeline import file_organizer

    decisions = st.session_state.get("review_decisions", {})
    if not decisions:
        return

    cand_lookup = {c.candidate_id: c for c in result.candidates}
    storage = LocalStorage()
    dest = st.session_state.get("dest_folder", str(config.OUTPUT_DIR))

    for doc in result.documents:
        decision = decisions.get(doc.source_path)
        if not decision or decision["action"] == "accept":
            continue
        # Override candidate and type then re-organise
        cid = decision.get("candidate_id", "")
        if cid in cand_lookup:
            doc.candidate = cand_lookup[cid]
        doc.document_type = decision.get("document_type", doc.document_type)
        doc.needs_review = False

    file_organizer.organize(
        [d for d in result.documents if d.source_path in decisions],
        storage=storage,
        output_folder=dest,
    )


# ── Step 7: Download Report ───────────────────────────────────────────────────

def step_7_download_report() -> None:
    st.header("7 · Download Report")

    result = st.session_state.get("pipeline_result")
    if result is None:
        st.info("Run the pipeline first.")
        return

    # Final metrics
    m = result.metrics
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Documents", m.get("total_documents", 0))
    c2.metric("Unique", m.get("unique_documents", 0))
    c3.metric("Duplicates Removed", m.get("duplicates", 0))
    c4.metric("Need Review", m.get("needs_review", 0))

    # Excel download
    if result.excel_report_path and Path(result.excel_report_path).exists():
        with open(result.excel_report_path, "rb") as fh:
            st.download_button(
                "⬇  Download Excel Report",
                data=fh.read(),
                file_name=Path(result.excel_report_path).name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )
    else:
        st.warning("Excel report not found.")

    # Destination folder tree
    dest = st.session_state.get("dest_folder")
    if dest:
        with st.expander("📂 Destination Folder Structure", expanded=False):
            tree = _build_tree(Path(dest))
            st.code(tree, language=None)

        if st.button("📂 Open Destination Folder"):
            _open_folder(dest)

    st.session_state["download_done"] = True


def _build_tree(root: Path, prefix: str = "", max_depth: int = 3, depth: int = 0) -> str:
    if depth > max_depth or not root.exists():
        return ""
    lines = [str(root.name) + "/"]
    items = sorted(root.iterdir(), key=lambda p: (p.is_file(), p.name))
    for i, item in enumerate(items[:40]):  # cap to avoid huge output
        connector = "└── " if i == len(items) - 1 else "├── "
        if item.is_dir():
            sub = _build_tree(item, prefix + ("    " if i == len(items) - 1 else "│   "), max_depth, depth + 1)
            lines.append(prefix + connector + sub)
        else:
            lines.append(prefix + connector + item.name)
    return "\n".join(lines)


def _open_folder(path: str) -> None:
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", Path(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as exc:
        st.warning(f"Could not open folder: {exc}")


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    _setup_page()
    model = _render_sidebar()

    st.title("BGV Document Processor")
    st.caption("Local-first · AI-assisted · Phase 1 PoC")
    st.divider()

    # Steps shown progressively: each step requires previous to be complete
    step_1_upload_roster()

    if not st.session_state.get("roster_done"):
        return

    step_2_select_documents()

    if not st.session_state.get("doctypes_done"):
        return

    step_3_source_folder()

    if not st.session_state.get("source_done"):
        return

    step_4_destination_folder()

    if not st.session_state.get("dest_done"):
        return

    step_5_run_processing(model)

    if not st.session_state.get("pipeline_done"):
        return

    result = st.session_state.get("pipeline_result")
    if result:
        low_conf_count = result.metrics.get("needs_review", 0)
        if low_conf_count > 0 and not st.session_state.get("review_done"):
            step_6_review_uncertain()
            return
        else:
            st.session_state.setdefault("review_done", True)

    step_7_download_report()


if __name__ == "__main__":
    main()
