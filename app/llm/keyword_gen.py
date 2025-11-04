from __future__ import annotations
from typing import List
import os


def generate_keywords_via_llm(goal: str) -> List[str]:
    """Optionally call OpenAI to generate high-relevance keywords.
    Returns up to ~10 phrases. Falls back to heuristic if no key.
    """
    # Prefer Ali Bailian (Qwen) if provided
    ali_key = os.getenv("DASHSCOPE_API_KEY") or os.getenv("ALIYUN_DASHSCOPE_API_KEY")
    if ali_key:
        try:
            from http import HTTPStatus  # noqa: F401
            from dashscope import Generation  # type: ignore

            model = os.getenv("DASHSCOPE_MODEL", "qwen-plus")
            prompt = (
                "基于以下研究主题，输出10-12个高相关检索短语（中英混合可），"
                "避免过长，按相关度从高到低，以换行分隔：\n主题：" + goal
            )
            rsp = Generation.call(model=model, prompt=prompt)
            text = (rsp.get("output", {}) or {}).get("text", "") if isinstance(rsp, dict) else ""
            kws = [line.strip("- •\t ") for line in text.splitlines() if line.strip()]
            out: List[str] = []
            seen = set()
            for k in kws:
                kl = k.lower()
                if kl in seen:
                    continue
                seen.add(kl)
                out.append(k)
                if len(out) >= 12:
                    break
            if out:
                return out
        except Exception:
            pass

    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("AZURE_OPENAI_API_KEY")
    if api_key:
        try:
            from openai import OpenAI  # type: ignore

            client = OpenAI()  # reads env vars
            prompt = (
                "基于以下研究主题，输出10-12个高相关检索短语（中英混合可），"
                "避免过长，按相关度从高到低，以换行分隔：\n主题：" + goal
            )
            resp = client.chat.completions.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=400,
            )
            text = resp.choices[0].message.content or ""
            kws = [line.strip("- •\t ") for line in text.splitlines() if line.strip()]
            out: List[str] = []
            seen = set()
            for k in kws:
                kl = k.lower()
                if kl in seen:
                    continue
                seen.add(kl)
                out.append(k)
                if len(out) >= 12:
                    break
            if out:
                return out
        except Exception:
            pass

    return _heuristic(goal)


def _heuristic(goal: str) -> List[str]:
    g = goal.strip()
    base = [g, f"{g} 综述", f"{g} 最新进展", f"{g} review", f"{g} recent advances"]
    return base
