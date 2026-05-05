# BGV Document Processing System

Local-first, AI-assisted Background Verification (BGV) document classification and
organization pipeline. Ingests a heap of mixed candidate documents, classifies each
one (Aadhaar, PAN, Passport, Degree, Resume, ...), deduplicates, renames, and writes
them into per-candidate folders, with an Excel summary report.

The system runs **entirely on local infrastructure** in Phase 1 (Ollama for AI),
gains cloud-storage and stronger ML in Phase 2, and adds enterprise workflow
controls (review queue, audit, RBAC, webhooks) in Phase 3.

---

## Phase Roadmap

| Phase | Goal | Headline capabilities |
|-------|------|----------------------|
| **1 - PoC**            | Prove the loop end-to-end on a workstation | Local FS only, basic text extraction (pypdf + Tesseract), rule-based + Ollama classification, byte-hash dedup, Excel report, Streamlit UI |
| **2 - Enhanced**       | Production-grade processing                | Google Drive I/O, OCR preprocessing pipeline (deskew/denoise/binarize), perceptual image hash + semantic text similarity dedup, multi-model Ollama selector |
| **3 - Enterprise**     | Workflow + governance                      | Human-in-the-loop review queue, audit trail, retry pipeline, role-based access (HR admin / reviewer), audit log export, webhook notifications |

Each phase **only adds** to the surface area defined in this scaffold. No phase
rewrites earlier code; capabilities are gated by feature flags in `config.py`.

---

## Architecture

```
                     +--------------------+
                     |   app.py (UI)      |
                     |  Streamlit, 7-step |
                     +----------+---------+
                                |
                                v
                     +----------+---------+
                     | pipeline/          |
                     |   orchestrator.py  |
                     +----------+---------+
                                |
   +----------------+-----------+-----------+----------------+
   |                |                       |                |
   v                v                       v                v
input_loader   text_extractor          segmenter       rule_engine
   |                |                       |                |
   +----------------+-----------+-----------+                |
                                v                            v
                         ai_classifier <----- (low-conf) ----+
                                |
                                v
                          deduplicator
                                |
                                v
                          file_organizer ----> integrations/StorageBackend
                                |                       |
                                v                       +--> local_storage  (P1)
                          excel_generator               +--> google_drive   (P2)
                                |
                                v
                       (P3) review_queue / audit_log / notifier
```

### Key seams (interfaces)

- **`integrations/storage_base.StorageBackend`** - all I/O goes through this.
  Phase 1 wires `LocalStorage`, Phase 2 wires `GoogleDriveStorage`, both implement
  the same surface so the pipeline never needs to change.
- **`pipeline/ai_classifier.classify_document`** - Ollama call site. Phase 2
  flips a flag and gets a model picker without touching the orchestrator.
- **`review/*`** - dormant in P1/P2, activated by `ENABLE_REVIEW_QUEUE` in P3.
  The orchestrator already has the hook points; they no-op until the flag flips.

### Feature flags (single source of truth: `config.py`)

```python
ENABLE_GOOGLE_DRIVE   = False  # Phase 2
ENABLE_ADVANCED_DEDUP = False  # Phase 2
ENABLE_MULTI_MODEL    = False  # Phase 2
ENABLE_REVIEW_QUEUE   = False  # Phase 3
ENABLE_AUDIT_LOG      = False  # Phase 3
ENABLE_WEBHOOKS       = False  # Phase 3
```

Flip a flag, restart - no code changes.

---

## Repository layout

```
bgv_system/
├── app.py                       # Streamlit entry point (7-step UI)
├── config.py                    # All config + feature flags
├── requirements.txt             # All 3 phases pinned
│
├── pipeline/                    # Stateless processing stages
│   ├── orchestrator.py          # Coordinates the full run
│   ├── input_loader.py          # Candidate Excel -> records
│   ├── text_extractor.py        # PDF / image / DOCX -> text
│   ├── segmenter.py             # Multi-doc PDFs -> single-doc chunks
│   ├── rule_engine.py           # Regex / keyword classifier
│   ├── ai_classifier.py         # Ollama fallback classifier
│   ├── deduplicator.py          # byte / perceptual / semantic
│   ├── file_organizer.py        # Rename + place via StorageBackend
│   └── excel_generator.py       # Final report
│
├── integrations/                # Side-effectful boundaries
│   ├── storage_base.py          # StorageBackend ABC
│   ├── local_storage.py         # P1 implementation
│   └── google_drive.py          # P2 implementation
│
├── review/                      # P3 only - dormant earlier
│   ├── review_queue.py
│   ├── audit_log.py
│   └── notifier.py
│
├── utils/
│   ├── logger.py
│   ├── file_utils.py
│   └── text_utils.py
│
└── tests/
    ├── test_rule_engine.py
    ├── test_ai_classifier.py
    ├── test_deduplicator.py
    └── sample_data/
```

---

## Quick start (Phase 1)

```bash
# 1. Create venv, install deps
python -m venv .venv
.venv\Scripts\activate         # Windows
pip install -r requirements.txt

# 2. Install + run Ollama, pull the default model
ollama pull qwen2.5:7b

# 3. Install Tesseract OCR (Windows: https://github.com/UB-Mannheim/tesseract/wiki)
#    and Poppler (for pdf2image).

# 4. Generate sample data
python tests/sample_data/generate_sample_data.py

# 5. Launch UI
streamlit run app.py
```

---

## Conventions

- All paths use `pathlib.Path` - never `os.path` strings.
- All public functions have type hints.
- Per-module logger: `logger = get_logger(__name__)`.
- Feature-flag callers, not callees: `if config.ENABLE_X: do_x()` at the call site.
- Stubs are marked `# PHASE N: Implement this in Prompt N` and raise
  `NotImplementedError` with a message naming the phase.
