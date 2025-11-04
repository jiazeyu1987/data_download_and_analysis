from __future__ import annotations
import os
import re
from typing import Optional


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def contains_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def translate_to_english(text: str) -> str:
    """Translate to English using available providers in order:
    1) Ali DashScope (Qwen) if DASHSCOPE_API_KEY set
    2) OpenAI if OPENAI_API_KEY set
    3) MyMemory public API (best-effort, no key)
    Falls back to original on failure or when no CJK present.
    """
    if not text or not contains_cjk(text):
        return text

    # 1) DashScope (Qwen)
    if os.getenv("DASHSCOPE_API_KEY") or os.getenv("ALIYUN_DASHSCOPE_API_KEY"):
        try:
            from dashscope import Generation  # type: ignore

            model = os.getenv("DASHSCOPE_MODEL", "qwen-plus")
            prompt = f"请将以下内容翻译成英文，保持学术检索友好且简洁：\n{text}"
            rsp = Generation.call(model=model, prompt=prompt)
            out = (rsp.get("output", {}) or {}).get("text", "") if isinstance(rsp, dict) else ""
            if out:
                return out.strip()
        except Exception:
            pass

    # 2) OpenAI
    if os.getenv("OPENAI_API_KEY") or os.getenv("AZURE_OPENAI_API_KEY"):
        try:
            from openai import OpenAI  # type: ignore

            client = OpenAI()
            prompt = f"Translate to concise, academic English for search: {text}"
            resp = client.chat.completions.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=120,
            )
            out = resp.choices[0].message.content or ""
            if out:
                return out.strip()
        except Exception:
            pass

    # 3) MyMemory public API
    try:
        import requests

        url = "https://api.mymemory.translated.net/get"
        r = requests.get(url, params={"q": text, "langpair": "zh-CN|en-US"}, timeout=10)
        if r.ok:
            data = r.json()
            out = ((data or {}).get("responseData") or {}).get("translatedText")
            if out:
                return out
    except Exception:
        pass

    return text

