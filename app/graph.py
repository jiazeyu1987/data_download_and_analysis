from __future__ import annotations
import time
import heapq
import os
from typing import Optional
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from .state import State, Paper
from .config import (
    DEFAULT_SOURCES,
    DEFAULT_POOL_FACTOR,
    DEFAULT_DOWNLOAD_CONCURRENCY,
    SUPERVISOR_STALL_SECONDS,
)
from .searchers import parallel_search_multi_source, build_tiers_from_goal
from .scoring import dedup_and_score
from .scoring.enrich import enrich_and_rescore
from .downloaders import try_download_pdf
from .utils.fs import ensure_dir, safe_filename
from .utils.naming import make_short_name
from .llm.summarize import summarize_and_append_paper


def now() -> float:
    return time.time()


def heartbeat(state: State, msg: str) -> None:
    state["last_progress_ts"] = now()
    state["logs"].append(msg)


def push_candidates(state: State, papers):
    for p in papers:
        pid = p["id"]
        if pid in state["downloaded"] or pid in state["paper_index"]:
            continue
        state["paper_index"][pid] = p
        heapq.heappush(state["candidates"], (-float(p.get("score", 0.0)), pid))


def pop_top_candidate(state: State) -> Optional[Paper]:
    while state["candidates"]:
        _, pid = heapq.heappop(state["candidates"])
        p = state["paper_index"].get(pid)
        if p and pid not in state["downloaded"]:
            return p
    return None


async def node_plan(state: State) -> State:
    if not state.get("tiers"):
        state["tiers"] = build_tiers_from_goal(state["goal"])
        state["tier_idx"] = 0
    # Prepare task directory
    if not state.get("output_root"):
        state["output_root"] = ensure_dir("outputs")
    if not state.get("task_dir"):
        ts = int(now())
        try:
            short = make_short_name(state["goal"]) if state.get("goal") else "task"
        except Exception as e:
            # Fallback for any regex-related issues
            short = safe_filename(state.get("goal") or "task")[:8] or "task"
            heartbeat(state, f"naming-fallback: {type(e).__name__}: {e}")
        folder = f"{safe_filename(short)}_{ts}"
        state["task_dir"] = ensure_dir(os.path.join(state["output_root"], folder))
    heartbeat(state, f"Planned tiers={len(state['tiers'])}")
    return state


async def node_search(state: State) -> State:
    tier = state["tiers"][state["tier_idx"]]
    results = await parallel_search_multi_source(tier["queries"], state["sources"], tier)
    deduped_scored = dedup_and_score(results)
    # Enrich top candidates with impact proxy and rescore
    try:
        deduped_scored = await enrich_and_rescore(deduped_scored, top_k=50)
    except Exception as _e:
        heartbeat(state, f"enrich-error: {type(_e).__name__}")
    push_candidates(state, deduped_scored)
    heartbeat(
        state,
        f"Search tier={state['tier_idx']} add={len(deduped_scored)} pool={len(state['candidates'])}",
    )
    return state


async def node_download(state: State) -> State:
    tasks = []
    while (
        len(tasks) < DEFAULT_DOWNLOAD_CONCURRENCY
        and len(state["downloaded"]) < state["target_n"]
    ):
        p = pop_top_candidate(state)
        if not p:
            break
        import asyncio

        tasks.append(asyncio.create_task(try_download_pdf(p, state["task_dir"])))
    if tasks:
        import asyncio

        done = await asyncio.gather(*tasks, return_exceptions=True)
        success = 0
        for res in done:
            if isinstance(res, Exception):
                continue
            ok, paper = res
            if ok:
                state["downloaded"][paper["id"]] = paper
                # record reference
                lp = (paper.get("meta") or {}).get("local_pdf")
                if lp:
                    state.setdefault("references", {})[paper["id"]] = {
                        "title": paper.get("title"),
                        "doi": paper.get("doi"),
                        "url": paper.get("url"),
                        "local_pdf": lp,
                        "source": paper.get("source"),
                    }
                # append per-paper summary into output.md (best-effort)
                try:
                    await summarize_and_append_paper(paper, state["task_dir"])
                except Exception as _e:
                    heartbeat(state, f"summary-error: {type(_e).__name__}")
                success += 1
            else:
                pid = paper["id"]
                state["failures"][pid] = state["failures"].get(pid, 0) + 1
        heartbeat(state, f"Download ok={success} total={len(state['downloaded'])}")
    return state


async def node_supervise(state: State) -> State:
    stalled = now() - state["last_progress_ts"] > SUPERVISOR_STALL_SECONDS
    timeup = now() > state["timebox_end"]
    pool_min = int(state["target_n"] * state["pool_factor"])
    pool_sz = len(state["candidates"])
    # bump supervise cycles
    state["supervise_cycles"] = state.get("supervise_cycles", 0) + 1
    # If at most-relevant tier (0) and we already have at least target candidates, don't widen
    if state["tier_idx"] == 0 and len(state["candidates"]) >= state["target_n"]:
        heartbeat(state, "Supervisor: tier0 has enough candidates; no widen")
    elif (pool_sz < pool_min or stalled) and state["tier_idx"] < len(state["tiers"]) - 1:
        state["tier_idx"] += 1
        heartbeat(state, f"Supervisor widen tier={state['tier_idx']}")
    if timeup:
        heartbeat(state, "Supervisor timebox reached")
    # decide stop if no way forward
    at_last_tier = state["tier_idx"] >= len(state["tiers"]) - 1
    if timeup and len(state["downloaded"]) >= 1:
        # time up but got some results: end gracefully
        state["should_end"] = True
        state["stop_reason"] = "timebox"
    elif at_last_tier and stalled and pool_sz == 0 and len(state["downloaded"]) == 0:
        state["should_end"] = True
        state["stop_reason"] = "no_results_last_tier"
    elif state["supervise_cycles"] >= 50:
        state["should_end"] = True
        state["stop_reason"] = "supervise_cycles_limit"
    return state


def edge_after_search(state: State):
    pool_min = state["target_n"] if state["tier_idx"] == 0 else int(state["target_n"] * state["pool_factor"])
    if len(state["candidates"]) >= pool_min:
        return "download"
    return "supervise"


def edge_after_download(state: State):
    if len(state["downloaded"]) >= state["target_n"]:
        return "end"
    return "supervise"


def edge_after_supervise(state: State):
    if state.get("should_end"):
        return "end"
    return "search"


def build_app(db_path: str = "langgraph.db"):
    builder = StateGraph(State)
    builder.add_node("plan", node_plan)
    builder.add_node("search", node_search)
    builder.add_node("download", node_download)
    builder.add_node("supervise", node_supervise)

    builder.set_entry_point("plan")
    builder.add_edge("plan", "search")
    builder.add_conditional_edges(
        "search", edge_after_search, {"download": "download", "supervise": "supervise"}
    )
    builder.add_conditional_edges(
        "download", edge_after_download, {"end": END, "supervise": "supervise"}
    )
    builder.add_conditional_edges("supervise", edge_after_supervise, {"end": END, "search": "search"})

    checkpointer = MemorySaver()
    return builder.compile(checkpointer=checkpointer)


def init_state(goal: str, hours: float, target_n: int) -> State:
    return State(
        goal=goal,
        tiers=[],
        tier_idx=0,
        sources=list(DEFAULT_SOURCES),
        target_n=target_n,
        pool_factor=DEFAULT_POOL_FACTOR,
        candidates=[],
        paper_index={},
        downloaded={},
        failures={},
        last_progress_ts=now(),
        timebox_end=now() + hours * 3600.0,
        logs=[],
        should_end=False,
        stop_reason="",
        supervise_cycles=0,
    )
