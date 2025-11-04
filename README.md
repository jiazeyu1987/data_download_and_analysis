# LangGraph Skeleton: 20-Paper Downloader

This is a minimal runnable LangGraph project skeleton for the scenario: plan → search → download → supervise, until N papers are downloaded (default N=20).

Now includes real API-based searchers (OpenAlex, Semantic Scholar, Crossref, arXiv) with per-source concurrency limits and retry backoff, plus a downloader that verifies PDF availability via HEAD/GET (no file persistence by default).

## Structure
- `app/state.py` — State and Paper types.
- `app/config.py` — Default parameters.
- `app/searchers/tiers.py` — Tiered keyword generation.
- `app/searchers/real.py` — Real multi-source search (OpenAlex/SS/Crossref/arXiv) with backoff.
- `app/scoring/score.py` — Dedup and simple scoring.
- `app/downloaders/real.py` — Async PDF availability checker (HEAD/GET with content-type check).
- `app/graph.py` — LangGraph nodes, edges, checkpointing (SQLite).
- `app/run.py` — Stream events runner.

## Install
```bash
pip install -r requirements.txt
```

## Run
```bash
python -m app.run "magnesium alloy recent advances" 0.1 20 ./outputs
```
- Arg1: goal/topic
- Arg2: hours (timebox)
- Arg3: target N
- Arg4: output root directory (default `./outputs`)

## Notes
- Respect API rate limits; this project limits per-source concurrency (≈2) and retries with exponential backoff.
- The downloader only verifies PDF availability; to persist files, extend `app/downloaders/real.py` to stream responses to disk and record paths in state.
  - Already enabled: PDFs are streamed to `outputs/<goal>_<timestamp>/` and sidecar JSON metadata is written per paper. A combined `references_index.json` is generated at the end.
- Optional env vars:
  - `S2_API_KEY` or `SEMANTIC_SCHOLAR_API_KEY` — Semantic Scholar quota.
  - `CROSSREF_MAILTO` — Crossref/OpenAlex polite usage contact email.
