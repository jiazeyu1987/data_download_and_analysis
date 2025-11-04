from __future__ import annotations
import asyncio
from typing import List, Dict, Any, Optional
import aiohttp


async def _openalex_get_work(session: aiohttp.ClientSession, doi: str) -> Optional[Dict[str, Any]]:
    url = f"https://api.openalex.org/works/doi:{doi}"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            if resp.status != 200:
                return None
            return await resp.json()
    except Exception:
        return None


async def _openalex_get_source(session: aiohttp.ClientSession, source_id: str) -> Optional[Dict[str, Any]]:
    url = f"https://api.openalex.org/sources/{source_id}"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            if resp.status != 200:
                return None
            return await resp.json()
    except Exception:
        return None


async def enrich_and_rescore(papers: List[Dict[str, Any]], top_k: int = 50) -> List[Dict[str, Any]]:
    # Only enrich top_k by current score
    items = sorted(papers, key=lambda x: float(x.get("score", 0.0)), reverse=True)[:top_k]
    doi_to_src: Dict[str, str] = {}
    async with aiohttp.ClientSession(headers={"User-Agent": "LangGraph-Downloader/0.1"}) as session:
        tasks = []
        for p in items:
            doi = (p.get("doi") or "").lower()
            if not doi:
                continue
            tasks.append(_openalex_get_work(session, doi))
        works = await asyncio.gather(*tasks, return_exceptions=True) if tasks else []

        # map doi -> source_id
        i = 0
        for p in items:
            doi = (p.get("doi") or "").lower()
            if not doi:
                continue
            w = works[i]
            i += 1
            if isinstance(w, Exception) or not isinstance(w, dict):
                continue
            hv = (w.get("host_venue") or {})
            sid = hv.get("id")
            if sid:
                doi_to_src[doi] = sid

        # fetch sources
        src_ids = list(set(doi_to_src.values()))
        src_tasks = [_openalex_get_source(session, sid) for sid in src_ids]
        src_datas = await asyncio.gather(*src_tasks, return_exceptions=True) if src_tasks else []
        src_map: Dict[str, float] = {}
        for sid, data in zip(src_ids, src_datas):
            if isinstance(data, Exception) or not isinstance(data, dict):
                continue
            ss = (data.get("summary_stats") or {})
            # 2yr_mean_citedness as impact proxy
            imp = ss.get("2yr_mean_citedness")
            if isinstance(imp, (int, float)):
                src_map[sid] = float(imp)

    # apply impact to meta + rescore
    out: List[Dict[str, Any]] = []
    for p in papers:
        meta = p.get("meta") or {}
        doi = (p.get("doi") or "").lower()
        sid = doi_to_src.get(doi)
        if sid and sid in src_map:
            meta["impact_proxy"] = float(src_map[sid])
            p["meta"] = meta
        # Compose final score: original + impact*0.6 if available
        base = float(p.get("score", 0.0))
        final = base
        if meta.get("impact_proxy"):
            try:
                final = base + 0.6 * float(meta.get("impact_proxy"))
            except Exception:
                pass
        p["score"] = final
        out.append(p)
    out.sort(key=lambda x: float(x.get("score", 0.0)), reverse=True)
    return out
