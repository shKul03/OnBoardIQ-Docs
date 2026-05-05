"""Phase 3 - human-in-the-loop review queue, audit log, notifications.

These modules are inert until the corresponding feature flags in `config`
are flipped (`ENABLE_REVIEW_QUEUE`, `ENABLE_AUDIT_LOG`, `ENABLE_WEBHOOKS`).
The orchestrator already has hook points; flipping the flag turns them on.
"""
