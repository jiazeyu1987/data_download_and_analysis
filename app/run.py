from __future__ import annotations
import sys
import time
import asyncio
from typing import Dict, Any
import os
from .graph import build_app, init_state


async def amain(argv=None):
    argv = argv or sys.argv[1:]
    goal = argv[0] if argv else "magnesium alloy recent advances"
    hours = float(argv[1]) if len(argv) > 1 else 0.1
    target = int(argv[2]) if len(argv) > 2 else 20
    out_root = argv[3] if len(argv) > 3 else "outputs"

    app = build_app()
    cfg: Dict[str, Any] = {"recursion_limit": 200, "configurable": {"thread_id": f"task-{int(time.time())}"}}
    state = init_state(goal, hours, target)
    state["output_root"] = out_root

    async for ev in app.astream(state, cfg):
        print(list(ev.keys())[0], "->", list(ev.values())[0])

    final = app.get_state(cfg)
    values = final.values
    print("Downloaded:", len(values.get("downloaded", {})))
    print("Logs:")
    for line in values.get("logs", [])[-10:]:
        print("-", line)
    # Skipped: do not write any JSON files into the PDF folder per request.


if __name__ == "__main__":
    asyncio.run(amain())
