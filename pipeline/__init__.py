"""Document-processing pipeline.

Stages are pure functions where possible. State is carried through small,
typed dataclasses defined in `pipeline.orchestrator` (for cross-stage data)
or inside each stage module (for stage-local data).
"""
