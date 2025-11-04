from __future__ import annotations
import os
import asyncio
import threading
import time
from typing import Dict, Any
from flask import Flask, request, jsonify, render_template
import traceback
import importlib
from app.llm.translate import translate_to_english

from app.graph import build_app, init_state
import app.config as cfg


app = Flask(__name__, template_folder="templates", static_folder="static")

tasks: Dict[str, Dict[str, Any]] = {}
lock = threading.Lock()


def _apply_runtime_config(years_back: int | None, allowed_types: str | None):
    if years_back is not None:
        try:
            cfg.DEFAULT_YEARS_BACK = int(years_back)
        except Exception:
            pass
    if allowed_types:
        cfg.DEFAULT_ALLOWED_TYPES = [t.strip() for t in allowed_types.split(",") if t.strip()]


def _set_env(openai_key: str | None, s2_key: str | None, mailto: str | None):
    if openai_key:
        os.environ["OPENAI_API_KEY"] = openai_key
    if s2_key:
        os.environ["S2_API_KEY"] = s2_key
    if mailto:
        os.environ["CROSSREF_MAILTO"] = mailto
        os.environ["OPENALEX_MAILTO"] = mailto


async def _run_task_async(task_id: str, params: Dict[str, Any]):
    g = params["goal"]
    hours = float(params.get("hours", 0.5))
    target = int(params.get("target", 20))
    out_root = params.get("out_root") or "./outputs"
    sources = params.get("sources") or ["openalex", "semanticscholar", "crossref", "arxiv"]

    # Update runtime config and env
    _apply_runtime_config(params.get("years_back"), params.get("allowed_types"))
    _set_env(params.get("openai_key"), params.get("s2_key"), params.get("mailto"))

    # Reload key modules to avoid stale imports when server stays up
    try:
        import app.utils.naming as naming
        import app.graph as graph_mod
        importlib.reload(naming)
        importlib.reload(graph_mod)
    except Exception:
        pass
    from app.graph import build_app, init_state  # rebind after reload
    graph = build_app()
    cfg_obj = {"recursion_limit": int(params.get("recursion_limit", 200)), "configurable": {"thread_id": task_id}}
    state = init_state(g, hours, target)
    state["output_root"] = out_root
    state["sources"] = sources

    try:
        async for ev in graph.astream(state, cfg_obj):
            with lock:
                entry = tasks.get(task_id)
                if not entry:
                    continue
                # Merge minimal diagnostics
                entry["last_event"] = list(ev.keys())[0]
                vals = ev[list(ev.keys())[0]]
                if isinstance(vals, dict):
                    entry["downloaded"] = len((vals.get("downloaded") or {}))
                    entry["tier_idx"] = vals.get("tier_idx")
                    entry["task_dir"] = vals.get("task_dir") or entry.get("task_dir")
                    try:
                        entry["pool_size"] = len(vals.get("candidates") or [])
                    except Exception:
                        pass
                    # keep last few logs to help debug
                    logs = vals.get("logs") or []
                    if isinstance(logs, list) and logs:
                        entry["logs_tail"] = logs[-6:]
                entry["ts"] = time.time()
        # finalize with last state snapshot
        final_state = graph.get_state(cfg_obj).values
        final_downloaded = len((final_state.get("downloaded") or {}))
        stop_reason = final_state.get("stop_reason") or ""
        target = int(params.get("target", 20))
        msg = ""
        label = stop_reason
        if final_downloaded >= target:
            label = "target_met"
            msg = f"已达到目标数量: {final_downloaded}/{target}"
        elif stop_reason == "timebox":
            msg = f"时间到，已下载 {final_downloaded}/{target} 篇（未达标）"
        elif stop_reason == "no_results_last_tier":
            msg = f"已放宽到最后一层仍无结果，已下载 {final_downloaded}/{target} 篇"
        elif stop_reason == "supervise_cycles_limit":
            msg = f"监督轮数达到上限，已下载 {final_downloaded}/{target} 篇"
        else:
            msg = f"已结束，已下载 {final_downloaded}/{target} 篇"

        # overall summary once at end
        try:
            from app.llm.summarize import summarize_overall_and_append
            papers = list((final_state.get("downloaded") or {}).values())
            if papers:
                await summarize_overall_and_append(papers, final_state.get("task_dir") or params.get("out_root") or "./outputs")
        except Exception:
            pass

        with lock:
            if task_id in tasks:
                tasks[task_id]["status"] = "done"
                tasks[task_id]["final_downloaded"] = final_downloaded
                tasks[task_id]["stop_reason"] = label
                tasks[task_id]["message"] = msg
    except Exception as e:
        with lock:
            if task_id in tasks:
                tasks[task_id]["status"] = "error"
                tasks[task_id]["error"] = str(e)
                tasks[task_id]["trace"] = traceback.format_exc()


def _start_background(task_id: str, params: Dict[str, Any]):
    async def runner():
        await _run_task_async(task_id, params)

    def thread_fn():
        asyncio.run(runner())

    t = threading.Thread(target=thread_fn, daemon=True)
    t.start()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/start", methods=["POST"])
def start():
    data = request.json or {}
    goal_raw = (data.get("goal") or "").strip()
    goal = translate_to_english(goal_raw)
    if not goal:
        return jsonify({"ok": False, "error": "goal is required"}), 400
    task_id = f"task-{int(time.time())}"
    params = {
        "goal": goal,
        "goal_raw": goal_raw,
        "hours": data.get("hours", 0.5),
        "target": data.get("target", 20),
        "out_root": data.get("out_root") or "./outputs",
        "sources": data.get("sources") or ["openalex", "semanticscholar", "crossref", "arxiv"],
        "years_back": data.get("years_back"),
        "allowed_types": data.get("allowed_types"),
        "openai_key": data.get("openai_key"),
        "s2_key": data.get("s2_key"),
        "mailto": data.get("mailto"),
    }
    with lock:
        tasks[task_id] = {"status": "running", "params": params, "downloaded": 0, "ts": time.time(), "translated_goal": goal}
    _start_background(task_id, params)
    return jsonify({"ok": True, "task_id": task_id})


@app.route("/status/<task_id>")
def status(task_id: str):
    with lock:
        info = tasks.get(task_id)
        if not info:
            return jsonify({"ok": False, "error": "not found"}), 404
        return jsonify({"ok": True, **info})


def main():
    app.run(host="127.0.0.1", port=5000, debug=False)


if __name__ == "__main__":
    main()
