from __future__ import annotations
import os
import asyncio
from typing import Tuple, Optional, Dict, Any

import aiohttp

from ..state import Paper
from ..utils.fs import ensure_dir, safe_filename


async def _is_pdf_response(resp: aiohttp.ClientResponse) -> bool:
    ct = (resp.headers.get("Content-Type") or "").lower()
    if "application/pdf" in ct:
        return True
    # Some servers mislabel; check URL
    try:
        url = str(resp.url)
        if url.lower().endswith(".pdf"):
            return True
    except Exception:
        pass
    return False


async def _try_head_or_get(session: aiohttp.ClientSession, url: str, timeout: int = 20) -> bool:
    if not url:
        return False
    # Prefer HEAD then fallback GET
    try:
        async with session.head(url, timeout=aiohttp.ClientTimeout(total=timeout), allow_redirects=True) as resp:
            if resp.status == 200 and await _is_pdf_response(resp):
                return True
    except Exception:
        pass
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status == 200 and await _is_pdf_response(resp):
                # We could stream to disk here; for skeleton return success
                return True
    except Exception:
        pass
    return False


async def try_download_pdf(paper: Paper, save_dir: str) -> Tuple[bool, Paper]:
    # Attempt open-access PDF first, then fallback to generic URL; if ok, stream to disk
    meta = paper.get("meta") or {}
    pdf_url = meta.get("pdf_url") or ""
    url = paper.get("url") or ""
    ensure_dir(save_dir)

    async with aiohttp.ClientSession(headers={"User-Agent": "LangGraph-Downloader/0.1"}) as session:
        # Try Unpaywall via DOI for better OA PDF
        try:
            doi = (paper.get("doi") or "").lower()
            mail = os.getenv("CROSSREF_MAILTO") or os.getenv("OPENALEX_MAILTO")
            if doi and mail and not pdf_url:
                upw = f"https://api.unpaywall.org/v2/{doi}?email={mail}"
                async with session.get(upw, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        loc = (data.get("best_oa_location") or {})
                        pu = loc.get("url_for_pdf") or loc.get("url")
                        if pu:
                            pdf_url = pu
                            meta["pdf_url"] = pu
                            paper["meta"] = meta
        except Exception:
            pass
        target_url = None
        for u in (pdf_url, url):
            if not u:
                continue
            ok = await _try_head_or_get(session, u)
            if ok:
                target_url = u
                break

        if not target_url:
            await asyncio.sleep(0.02)
            return False, paper

        # Compose filename
        meta: Dict[str, Any] = paper.get("meta") or {}
        year = meta.get("year") or "na"
        base = f"{year}_{safe_filename(paper.get('title') or 'paper')}"
        pdf_path = os.path.join(save_dir, f"{base}.pdf")
        # Avoid overwrite by adding numeric suffix
        suffix = 1
        stem = pdf_path[:-4]
        while os.path.exists(pdf_path) and suffix < 1000:
            pdf_path = f"{stem}_{suffix}.pdf"
            suffix += 1

        # Stream and save
        try:
            async with session.get(target_url, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                if resp.status != 200:
                    return False, paper
                # chunked write
                with open(pdf_path, "wb") as f:
                    async for chunk in resp.content.iter_chunked(64 * 1024):
                        if not chunk:
                            continue
                        f.write(chunk)
        except Exception:
            return False, paper

        # update paper meta with local path
        paper["meta"] = {**meta, "local_pdf": pdf_path}
        await asyncio.sleep(0.02)
        return True, paper
