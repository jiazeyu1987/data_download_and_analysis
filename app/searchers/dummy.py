from __future__ import annotations
import hashlib
from typing import List, Dict, Any
from ..state import Paper


def _stable_int(s: str) -> int:
    h = hashlib.sha256(s.encode("utf-8", errors="ignore")).hexdigest()
    return int(h[:8], 16)


def parallel_search_multi_source(queries: List[str], sources: List[str], tier: Dict[str, Any]) -> List[Paper]:
    out: List[Paper] = []
    field = tier.get("field", "all")
    for q in queries:
        for src in sources:
            base = _stable_int(q + "|" + src + "|" + field)
            count = 2 + (base % 4)
            for i in range(count):
                pid = f"{src}:{base % 10000}:{i}"
                title = f"{q} - {src} - {i}"
                doi = f"10.fake/{src}.{(base+i)%9999}"
                url = f"https://example.org/{src}/{pid}"
                score = 0.5 + ((base >> (i % 16)) % 50) / 100.0
                out.append(
                    Paper(
                        id=pid,
                        doi=doi,
                        title=title,
                        url=url,
                        source=src,
                        score=score,
                        meta={"field": field, "query": q},
                    )
                )
    return out

