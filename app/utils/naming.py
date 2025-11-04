from __future__ import annotations
import re


_CN_STOP = set("最新研究进展关于对于以及和与对的之作用影响分析综述研究报告")


def make_short_name(goal: str, min_len: int = 2, max_len: int = 8) -> str:
    g = goal.strip()
    # Prefer Chinese compact name if contains CJK
    if re.search(r"[\u4e00-\u9fff]", g):
        # remove spaces and common punctuation (avoid unsupported \p classes)
        try:
            s = re.sub(r"[\s\.,;:!?，。；：！？、·【】\[\]\(\)（）《》<>\-_/\\|]+", "", g)
        except Exception:
            s = re.sub(r"\s+", "", g)
        try:
            # remove trivial chars
            s = "".join([ch for ch in s if ch not in _CN_STOP])
        except Exception:
            pass
        if not s:
            s = re.sub(r"\s+", "", g)
        return s[:max_len] if len(s) >= min_len else (g[:max_len] or "主题")
    # Non-CJK: keep key tokens
    tokens = re.findall(r"[A-Za-z0-9]+", g)
    if not tokens:
        return (g or "topic")[:max_len]
    s = " ".join(tokens[:3])
    s = s[:max_len]
    return s if len(s) >= min_len else (tokens[0][:max_len] if tokens else "topic")

