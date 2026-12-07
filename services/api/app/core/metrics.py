# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Prometheus metrics (§9.7) served at /metrics."""
from prometheus_client import Counter, Histogram

FEED_LATENCY = Histogram("feed_latency_seconds", "GET /v1/feed latency", ["cached"],
                         buckets=(0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 0.8, 1.2, 2.0, 5.0))
REQUEST_LATENCY = Histogram("request_latency_seconds", "Request latency by route", ["route", "status"])
SAFETY_BLOCK_TOTAL = Counter("safety_block_total", "Safety checks labeled unsafe", ["layer"])
FALLBACK_TOTAL = Counter("fallback_total", "Fallbacks taken", ["where"])
EVENTS_TOTAL = Counter("events_total", "Events accepted", ["type"])
BANDIT_UPDATES_TOTAL = Counter("bandit_updates_total", "LinUCB updates applied")
