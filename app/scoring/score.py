from __future__ import annotations
import re
from typing import List, Dict
from ..state import Paper


def _fingerprint(title: str) -> str:
    t = title.lower()
    t = re.sub(r"[^a-z0-9]+", "", t)
    return t


def dedup_and_score(results: List[Paper]) -> List[Paper]:
    seen: Dict[str, str] = {}
    out: List[Paper] = []
    for p in results:
        key = p.get("doi") or _fingerprint(p.get("title", ""))
        if key in seen:
            continue
        seen[key] = p["id"]
        out.append(p)
    out.sort(key=lambda x: x.get("score", 0.0), reverse=True)
    return out

