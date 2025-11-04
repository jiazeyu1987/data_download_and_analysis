from __future__ import annotations
from typing import Dict, Any, List
from ..llm.keyword_gen import generate_keywords_via_llm


def build_tiers_from_goal(goal: str) -> List[Dict[str, Any]]:
    topic = goal.strip()
    llm_kws = generate_keywords_via_llm(topic)
    # minimal bilingual expansion if Chinese detected
    en_hint = []
    tl = topic.lower()
    if ("镁" in topic) or ("magnesium" in tl or "mg " in tl):
        en_hint = ["magnesium alloy", "Mg alloy", "state of the art", "review", "trend"]

    tier1 = sorted(set([topic] + llm_kws), key=lambda x: (0, -len(x)))[:6]
    tier2 = tier1 + en_hint
    tier3 = tier2 + [f"{topic} progress", f"{topic} trend"]
    tier4 = [topic.split()[0] if len(topic.split()) else topic, topic]

    tiers: List[Dict[str, Any]] = [
        {"queries": tier1, "field": "title"},
        {"queries": tier2, "field": "title_abstract"},
        {"queries": tier3, "field": "all"},
        {"queries": tier4, "field": "all"},
    ]
    return tiers
