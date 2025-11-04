from __future__ import annotations

DEFAULT_SOURCES = [
    "openalex",
    "semanticscholar",
    "crossref",
    "pubmed",
    "arxiv",
]

DEFAULT_POOL_FACTOR = 1.5
DEFAULT_DOWNLOAD_CONCURRENCY = 5
DEFAULT_TIMEBOX_HOURS = 2.0
SUPERVISOR_STALL_SECONDS = 60

# Filtering defaults (can be overridden by env)
import os as _os

DEFAULT_YEARS_BACK = int(_os.getenv("PAPER_YEARS_BACK", "5"))
# Crossref/OpenAlex type names commonly used
DEFAULT_ALLOWED_TYPES = (
    _os.getenv(
        "PAPER_ALLOWED_TYPES",
        "journal-article,review-article,proceedings-article,book-chapter",
    )
    .strip()
    .split(",")
)
