"""PMN Gen 1 Feedback System.

Telemetry, aggregation, and feedback scoring for the learning loop.
"""

from .events import log_event, batch_log_events
from .aggregate import aggregate_feedback_for_signal, aggregate_all_pending
from .scoring import compute_feedback_score

__all__ = [
    "log_event",
    "batch_log_events",
    "aggregate_feedback_for_signal",
    "aggregate_all_pending",
    "compute_feedback_score",
]
