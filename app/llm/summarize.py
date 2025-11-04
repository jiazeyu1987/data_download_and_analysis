from __future__ import annotations
import os
import asyncio
from typing import List, Dict, Any, Optional

from ..utils.fs import append_text


async def _extract_pdf_text(pdf_path: str, max_chars: int = 8000) -> str:
    try:
        import pypdf
    except Exception:
        return ""
    def _read() -> str:
        try:
            reader = pypdf.PdfReader(pdf_path)
            texts: List[str] = []
            # read first few pages
            for i, page in enumerate(reader.pages[:5]):
                try:
                    t = page.extract_text() or ""
                except Exception:
                    t = ""
                if t:
                    texts.append(t)
                if sum(len(s) for s in texts) > max_chars:
                    break
            out = "\n".join(texts)
            return out[:max_chars]
        except Exception:
            return ""
    return await asyncio.to_thread(_read)


async def _llm_summarize_zh(prompt: str) -> Optional[str]:
    # Prefer DashScope (Qwen)
    if os.getenv("DASHSCOPE_API_KEY") or os.getenv("ALIYUN_DASHSCOPE_API_KEY"):
        try:
            from dashscope import Generation  # type: ignore
            model = os.getenv("DASHSCOPE_MODEL", "qwen-plus")
            rsp = Generation.call(model=model, prompt=prompt)
            if isinstance(rsp, dict):
                txt = (rsp.get("output", {}) or {}).get("text", "")
                if txt:
                    return txt.strip()
        except Exception:
            pass
    # Fallback to OpenAI
    if os.getenv("OPENAI_API_KEY") or os.getenv("AZURE_OPENAI_API_KEY"):
        try:
            from openai import OpenAI  # type: ignore
            client = OpenAI()
            resp = client.chat.completions.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=600,
            )
            txt = resp.choices[0].message.content or ""
            if txt:
                return txt.strip()
        except Exception:
            pass
    return None


async def summarize_and_append_paper(paper: Dict[str, Any], task_dir: str) -> None:
    title = paper.get("title") or "未命名论文"
    year = (paper.get("meta") or {}).get("year") or ""
    local_pdf = (paper.get("meta") or {}).get("local_pdf")
    text = ""
    if local_pdf:
        text = await _extract_pdf_text(local_pdf, max_chars=6000)
    prompt = (
        f"请用中文写一段约300字的学术风格总结，概括以下论文的研究背景、方法、主要发现与意义，避免无依据的内容。"
        f"\n标题：{title} {year}"
        f"\n若下方正文为空，则仅基于标题进行合理的综述式总结。\n正文片段：\n{text[:1500]}"
    )
    summary = await _llm_summarize_zh(prompt)
    if not summary:
        summary = f"本文（{title}）主要围绕主题展开，综述相关研究进展与趋势，强调方法与结果的意义，并指出后续可改进方向。"
    ext_link = (paper.get("meta") or {}).get("pdf_url") or paper.get("url") or ""
    impact = (paper.get("meta") or {}).get("impact_proxy")
    impact_str = f"{impact:.2f}" if isinstance(impact, (int, float)) else "-"
    md = (
        f"\n\n### {title} {year}\n"
        f"- 本地文件：{local_pdf or '无'}\n"
        f"- 下载链接：{ext_link or '无'}\n"
        f"- 来源：{paper.get('source') or ''}；影响因子(代理)：{impact_str}\n\n"
        f"{summary}\n"
    )
    append_text(os.path.join(task_dir, "output.md"), md)


async def summarize_overall_and_append(papers: List[Dict[str, Any]], task_dir: str) -> None:
    items = []
    for p in papers:
        t = p.get("title") or ""
        link = (p.get("meta") or {}).get("pdf_url") or p.get("url") or ""
        impact = (p.get("meta") or {}).get("impact_proxy")
        impact_str = f"{impact:.2f}" if isinstance(impact, (int, float)) else "-"
        items.append(f"- {t} | 链接: {link or '无'} | 影响因子(代理): {impact_str}")
    topics = "\n".join(items)
    prompt = (
        "请用中文写一段约300字的综合总结，针对以下论文（列表仅含标题），"
        "提炼共同主题、方法路径与主要进展，指出争议与不足，并给出未来方向。避免编造具体数据。\n论文标题：\n"
        + topics
    )
    summary = await _llm_summarize_zh(prompt)
    if not summary:
        summary = "综合这些论文，研究焦点集中在方法改进、性能提升与应用拓展，存在对比评测不足与数据标准不一致等问题，未来可在可解释性、泛化性与跨领域验证方面继续推进。"
    md = f"\n\n## 汇总总结\n{summary}\n"
    append_text(os.path.join(task_dir, "output.md"), md)
