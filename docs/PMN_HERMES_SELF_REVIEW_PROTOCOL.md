# PMN Hermes Self-Review Protocol

Hermes must read compact packets and the matching docs/standards file before judging a stage. It must not receive raw full-market dumps when Python can summarize them.

Decision options: publish, rewrite, rerank, research, reject, fallback, or escalate.

Every Hermes decision should log stage, packet_id, action, before_score, after_score, estimated tokens, accepted, reason, and decision_json in ai_decision_log when running inside PMN.

If Hermes is disabled, unavailable, or token-limited, PMN uses deterministic safe output and records the skipped gate in token ROI/component health/operator reports.
