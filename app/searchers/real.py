from __future__ import annotations
import asyncio
import json
import re
from typing import Any, Dict, List, Optional
import os

import aiohttp

from ..state import Paper
from ..config import DEFAULT_YEARS_BACK, DEFAULT_ALLOWED_TYPES


class _Limiter:
    def __init__(self, max_concurrency: int = 2):
        self.sem = asyncio.Semaphore(max_concurrency)

    async def __aenter__(self):
        await self.sem.acquire()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.sem.release()


async def _fetch_json(session: aiohttp.ClientSession, url: str, *, retries: int = 3) -> Optional[Dict[str, Any]]:
    backoff = 0.5
    for i in range(retries):
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status == 429 or 500 <= resp.status < 600:
                    ra = resp.headers.get("Retry-After")
                    wait = float(ra) if ra and ra.isdigit() else backoff
                    await asyncio.sleep(wait)
                    backoff *= 2
                    continue
                if resp.status != 200:
                    return None
                ct = resp.headers.get("Content-Type", "")
                if "application/json" in ct or url.endswith("json"):
                    return await resp.json(content_type=None)
                # Some APIs (Crossref) are JSON even if CT odd; try parse text
                text = await resp.text()
                try:
                    return json.loads(text)
                except Exception:
                    return None
        except Exception:
            await asyncio.sleep(backoff)
            backoff *= 2
    return None


async def _fetch_text(session: aiohttp.ClientSession, url: str, *, retries: int = 3) -> Optional[str]:
    backoff = 0.5
    for _ in range(retries):
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status == 429 or 500 <= resp.status < 600:
                    ra = resp.headers.get("Retry-After")
                    wait = float(ra) if ra and ra.isdigit() else backoff
                    await asyncio.sleep(wait)
                    backoff *= 2
                    continue
                if resp.status != 200:
                    return None
                return await resp.text()
        except Exception:
            await asyncio.sleep(backoff)
            backoff *= 2
    return None


def _score_year_citations(year: Optional[int], citations: Optional[int]) -> float:
    s = 0.0
    if citations is not None:
        try:
            import math

            s += min(1.5, math.log1p(int(citations)) / 5.0)
        except Exception:
            pass
    if year:
        try:
            s += max(0.0, (int(year) - 2015) * 0.05)
        except Exception:
            pass
    return s


def _paper(
    *,
    pid: str,
    doi: Optional[str],
    title: str,
    url: str,
    source: str,
    score: float,
    meta: Dict[str, Any],
) -> Paper:
    return Paper(id=pid, doi=doi, title=title, url=url, source=source, score=score, meta=meta)


async def _search_openalex(session: aiohttp.ClientSession, limiter: _Limiter, q: str, field: str) -> List[Paper]:
    # field: title|title_abstract|all
    base = "https://api.openalex.org/works"
    params = []
    if field == "title":
        params.append(f"filter=title.search:{aiohttp.helpers.requote_uri(q)}")
    else:
        params.append(f"search={aiohttp.helpers.requote_uri(q)}")
    params.append("per_page=20")
    mail = os.getenv("OPENALEX_MAILTO") or os.getenv("CROSSREF_MAILTO")
    if mail:
        params.append(f"mailto={aiohttp.helpers.requote_uri(mail)}")
    url = f"{base}?{'&'.join(params)}"
    async with limiter:
        data = await _fetch_json(session, url)
    out: List[Paper] = []
    if not data:
        return out
    for w in data.get("results", []) or []:
        wid = w.get("id") or "openalex:unknown"
        doi = (w.get("doi") or "").replace("https://doi.org/", "") or None
        title = w.get("title") or ""
        url1 = (w.get("primary_location") or {}).get("source") or {}
        host_url = url1.get("homepage_url") if isinstance(url1, dict) else None
        oa = w.get("open_access") or {}
        pdf_url = oa.get("oa_url")
        year = w.get("publication_year")
        cites = w.get("cited_by_count")
        score = 0.6 + _score_year_citations(year, cites)
        meta = {"pdf_url": pdf_url, "year": year, "citations": cites}
        out.append(_paper(pid=f"openalex:{wid}", doi=doi, title=title, url=pdf_url or host_url or "", source="openalex", score=score, meta=meta))
    return out


async def _search_semanticscholar(session: aiohttp.ClientSession, limiter: _Limiter, q: str, field: str) -> List[Paper]:
    base = "https://api.semanticscholar.org/graph/v1/paper/search"
    # The API doesn't support field scoping easily; use query as-is
    fields = "title,url,openAccessPdf,year,citationCount,externalIds,venue,publicationTypes"
    url = f"{base}?query={aiohttp.helpers.requote_uri(q)}&limit=20&fields={fields}"
    async with limiter:
        data = await _fetch_json(session, url)
    out: List[Paper] = []
    if not data:
        return out
    for p in data.get("data", []) or []:
        pid = p.get("paperId") or ""
        doi = (p.get("externalIds") or {}).get("DOI")
        title = p.get("title") or ""
        url1 = (p.get("openAccessPdf") or {}).get("url") or p.get("url") or ""
        year = p.get("year")
        cites = p.get("citationCount")
        ptypes = p.get("publicationTypes")
        score = 0.6 + _score_year_citations(year, cites)
        meta = {"pdf_url": (p.get("openAccessPdf") or {}).get("url"), "year": year, "citations": cites, "type": (ptypes[0] if isinstance(ptypes, list) and ptypes else None)}
        out.append(_paper(pid=f"ss:{pid}", doi=doi, title=title, url=url1, source="semanticscholar", score=score, meta=meta))
    return out


async def _search_crossref(session: aiohttp.ClientSession, limiter: _Limiter, q: str, field: str) -> List[Paper]:
    base = "https://api.crossref.org/works"
    # Crossref supports 'query.title' but keep simple
    qp = f"query.title={aiohttp.helpers.requote_uri(q)}" if field == "title" else f"query={aiohttp.helpers.requote_uri(q)}"
    mail = os.getenv("CROSSREF_MAILTO")
    url = f"{base}?{qp}&rows=20" + (f"&mailto={aiohttp.helpers.requote_uri(mail)}" if mail else "")
    async with limiter:
        data = await _fetch_json(session, url)
    out: List[Paper] = []
    if not data:
        return out
    for it in (data.get("message") or {}).get("items", []) or []:
        doi = it.get("DOI")
        title = (it.get("title") or [""])[0]
        url1 = it.get("URL") or ""
        year = None
        if it.get("issued") and it["issued"].get("date-parts"):
            try:
                year = it["issued"]["date-parts"][0][0]
            except Exception:
                year = None
        cites = it.get("is-referenced-by-count")
        pdf_link = None
        for lk in it.get("link", []) or []:
            if (lk.get("content-type") or "").startswith("application/pdf"):
                pdf_link = lk.get("URL")
                break
        score = 0.5 + _score_year_citations(year, cites)
        meta = {"pdf_url": pdf_link, "year": year, "citations": cites, "type": it.get("type")}
        out.append(_paper(pid=f"cr:{doi or title}", doi=doi, title=title, url=pdf_link or url1, source="crossref", score=score, meta=meta))
    return out


async def _search_arxiv(session: aiohttp.ClientSession, limiter: _Limiter, q: str, field: str) -> List[Paper]:
    # Atom feed
    import xml.etree.ElementTree as ET

    query = re.sub(r"\s+", "+", q)
    url = f"http://export.arxiv.org/api/query?search_query=all:{query}&start=0&max_results=20"
    async with limiter:
        text = await _fetch_text(session, url)
    out: List[Paper] = []
    if not text:
        return out
    try:
        root = ET.fromstring(text)
    except Exception:
        return out
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("a:entry", ns):
        title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
        id_text = (entry.findtext("a:id", default="", namespaces=ns) or "").strip()
        links = entry.findall("a:link", ns)
        pdf_url = ""
        html_url = id_text
        for l in links:
            if (l.attrib.get("type") or "").lower() == "application/pdf":
                pdf_url = l.attrib.get("href") or pdf_url
            if (l.attrib.get("rel") or "") == "alternate":
                html_url = l.attrib.get("href") or html_url
        year = None
        published = entry.findtext("a:published", default="", namespaces=ns)
        if published:
            try:
                year = int(published[:4])
            except Exception:
                year = None
        score = 0.4 + _score_year_citations(year, None)
        out.append(_paper(pid=f"arxiv:{id_text}", doi=None, title=title, url=pdf_url or html_url, source="arxiv", score=score, meta={"pdf_url": pdf_url, "year": year, "type": "preprint"}))
    return out


_SOURCE_IMPL = {
    "openalex": _search_openalex,
    "semanticscholar": _search_semanticscholar,
    "crossref": _search_crossref,
    "arxiv": _search_arxiv,
    # pubmed added below
}


async def _search_pubmed(session: aiohttp.ClientSession, limiter: _Limiter, q: str, field: str) -> List[Paper]:
    # Step 1: esearch to get IDs
    import urllib.parse as _up
    term = _up.quote(q)
    esearch = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&retmode=json&retmax=20&term={term}"
    async with limiter:
        es = await _fetch_json(session, esearch)
    ids = (((es or {}).get("esearchresult") or {}).get("idlist") or [])
    if not ids:
        return []
    id_str = ",".join(ids)
    esummary = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&retmode=json&id={id_str}"
    async with limiter:
        sm = await _fetch_json(session, esummary)
    docs = ((sm or {}).get("result") or {})
    out: List[Paper] = []
    for pid in ids:
        it = (docs.get(pid) or {})
        title = it.get("title") or ""
        # Try DOI in articleids list
        doi = None
        for aid in it.get("articleids", []) or []:
            if (aid.get("idtype") or "").lower() == "doi":
                doi = aid.get("value")
                break
        year = None
        try:
            year = int((it.get("pubdate") or "").split(" ")[0])
        except Exception:
            year = None
        url = f"https://pubmed.ncbi.nlm.nih.gov/{pid}/"
        score = 0.45 + _score_year_citations(year, None)
        meta = {"year": year, "type": it.get("pubtype", [None])[0] if isinstance(it.get("pubtype"), list) else None}
        out.append(_paper(pid=f"pubmed:{pid}", doi=doi, title=title, url=url, source="pubmed", score=score, meta=meta))
    return out

_SOURCE_IMPL["pubmed"] = _search_pubmed


def _allowed(meta: Dict[str, Any]) -> bool:
    # Year filter: keep only last DEFAULT_YEARS_BACK years if year present
    y = meta.get("year")
    try:
        y = int(y) if y is not None else None
    except Exception:
        y = None
    if isinstance(y, int):
        import datetime as _dt
        if y < (_dt.datetime.utcnow().year - DEFAULT_YEARS_BACK):
            return False
    # Type filter (if present)
    t = (meta.get("type") or "").lower()
    if t:
        allowed = [a.strip().lower() for a in DEFAULT_ALLOWED_TYPES]
        if t not in allowed and t not in ("preprint",):
            return False
    return True


async def parallel_search_multi_source(queries: List[str], sources: List[str], tier: Dict[str, Any]) -> List[Paper]:
    field = tier.get("field", "all")
    # build per-source limiters
    limiters = {s: _Limiter(2) for s in sources}
    tasks = []
    headers = {"User-Agent": "LangGraph-Downloader/0.1"}
    s2_key = os.getenv("S2_API_KEY") or os.getenv("SEMANTIC_SCHOLAR_API_KEY")
    if s2_key:
        headers["x-api-key"] = s2_key
    async with aiohttp.ClientSession(headers=headers) as session:
        for src in sources:
            impl = _SOURCE_IMPL.get(src)
            if not impl:
                continue
            for q in queries:
                tasks.append(impl(session, limiters[src], q, field))
        out: List[Paper] = []
        if tasks:
            groups = await asyncio.gather(*tasks, return_exceptions=True)
            for g in groups:
                if isinstance(g, Exception):
                    continue
                out.extend([p for p in g if _allowed(p.get("meta") or {})])
        return out
