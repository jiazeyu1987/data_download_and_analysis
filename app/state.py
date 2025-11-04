from __future__ import annotations
from typing import TypedDict, List, Dict, Any, Optional, Tuple


class Paper(TypedDict):
    id: str
    doi: Optional[str]
    title: str
    url: str
    source: str
    score: float
    meta: Dict[str, Any]


class State(TypedDict):
    goal: str
    tiers: List[Dict[str, Any]]
    tier_idx: int
    sources: List[str]
    target_n: int
    pool_factor: float
    candidates: List[Tuple[float, str]]
    paper_index: Dict[str, Paper]
    downloaded: Dict[str, Paper]
    failures: Dict[str, int]
    last_progress_ts: float
    timebox_end: float
    logs: List[str]
    output_root: str
    task_dir: str
    references: Dict[str, Any]
    should_end: bool
    stop_reason: str
    supervise_cycles: int
