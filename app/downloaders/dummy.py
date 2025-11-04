from __future__ import annotations
import asyncio
import random
from typing import Tuple
from ..state import Paper


async def try_download_pdf(paper: Paper) -> Tuple[bool, Paper]:
    await asyncio.sleep(0.05 + random.random() * 0.05)
    r = random.random()
    ok = r > 0.15
    return ok, paper

