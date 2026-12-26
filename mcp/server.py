"""TheGreatPlan 五年规划通本地 MCP Server（STDIO / Streamable HTTP，纯只读、口径红线强注入）。

暴露精确 7 个只读 Tools、3 个 Resources 与 3 个 Prompts：
- Tools: plan_search / plan_get_articles / sector_matrix_query / sector_drilldown /
         indicator_query / macro_query / event_trace
- Resources: tgp://meta/catalog / tgp://doc/{doc_id}/outline / tgp://region/{region_code}/dossier
- Prompts: tgp_sector_penetration_brief / tgp_province_compare / tgp_event_impact_assessment

启动方式（位于 mcp/ 目录内）：
    ../.venv/bin/python server.py
    ../.venv/bin/python server.py --transport streamable-http
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, List, Optional

# STDIO 铁律：stdout 仅允许输出 JSON-RPC 消息，所有日志一律导向 stderr
logging.basicConfig(
    level=logging.WARNING,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

MCP_DIR = Path(__file__).resolve().parent
if str(MCP_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_DIR))

try:
    from mcp.server.mcpserver import MCPServer  # mcp 2.x
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]  # mcp 1.x

try:
    from mcp.types import ToolAnnotations
    _READONLY_TOOL = ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
except Exception:
    _READONLY_TOOL = None

from tgp_mcp.build_index import DEFAULT_DB_PATH, build_index  # noqa: E402
from tgp_mcp.engine import JSON_CHAR_BUDGET, TheGreatPlanEngine  # noqa: E402

_ENGINE: Optional[TheGreatPlanEngine] = None


def _get_engine() -> TheGreatPlanEngine:
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    db_path = Path(os.environ.get("TGP_DB_PATH") or DEFAULT_DB_PATH).resolve()
    readonly = os.environ.get("TGP_DB_READONLY", "true").lower() not in ("0", "false", "no")
    site_base_url = os.environ.get("TGP_SITE_BASE_URL", "")
    if not db_path.is_file():
        logging.warning("Index DB missing at %s; building from data/ ...", db_path.name)
        with contextlib.redirect_stdout(sys.stderr):
            build_index(out_path=db_path)
    _ENGINE = TheGreatPlanEngine(db_path=db_path, readonly=readonly, site_base_url=site_base_url)
    return _ENGINE


def _dump(payload: Any) -> str:
    pretty = json.dumps(payload, ensure_ascii=False, indent=2)
    if len(pretty) <= JSON_CHAR_BUDGET:
        return pretty
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


mcp = MCPServer(
    "TheGreatPlan",
    instructions=(
        "TheGreatPlan 五年规划通本地只读投研与政策知识库（257 篇规划/7,619 章条、31×18 十五五重点行业矩阵、"
        "895 专栏/899 重大工程/24 攻关、32 区建议→纲要演进、635 量化指标、15 区×33 宏观统计、A-E 政策动态与 9 议题闭环）。"
        "请遵守两段式查证与口径铁律：先用 plan_search / sector_matrix_query / sector_drilldown(aggregate=True) 定位，再用 plan_get_articles 精读原文；"
        "严格尊重返回体顶层 `_warnings[]` 告警（五经普修订、宏观断点禁估算、宁夏财政支出 null、新疆公报要点、陕西无省级专项全本、"
        "doc_id=13 已 OCR 待抽指标、external_shock 隔离、惯例日历非事实、重号消歧与海洋经济 LQ 分母保护）。"
    ),
)


# ── Tools（精确 7 个高内聚只读工具）──


@mcp.tool(annotations=_READONLY_TOOL)
def plan_search(
    query: str = "",
    cycle: str = "",
    level: str = "",
    region: str = "",
    department: str = "",
    scope: str = "all",
    limit: int = 10,
    offset: int = 0,
) -> str:
    """全文与元数据检索 257 篇五年规划（支持两重/两新/AI+等简称扩展、32 区中文/两位码与期次/层级过滤）。"""
    return _dump(
        _get_engine().plan_search(
            query=query,
            cycle=cycle,
            level=level,
            region=region,
            department=department,
            scope=scope,
            limit=limit,
            offset=offset,
        )
    )


@mcp.tool(annotations=_READONLY_TOOL)
def plan_get_articles(
    doc_ref: str,
    article_seqs: Optional[List[str]] = None,
    seq_mode: str = "idx",
    offset: int = 0,
    limit: int = 4,
    char_offset: int = 0,
    max_chars: int = 1800,
    include_outline: bool = True,
    include_links: bool = False,
    include_supplements: bool = False,
) -> str:
    """按 doc_id、文号或标题精读规划章条原文（默认 seq_mode='idx' 1-based 位序，limit=4/硬顶 8，单条支持 char_offset 分页）。"""
    return _dump(
        _get_engine().plan_get_articles(
            doc_ref=doc_ref,
            article_seqs=article_seqs,
            seq_mode=seq_mode,
            offset=offset,
            limit=limit,
            char_offset=char_offset,
            max_chars=max_chars,
            include_outline=include_outline,
            include_links=include_links,
            include_supplements=include_supplements,
        )
    )


@mcp.tool(annotations=_READONLY_TOOL)
def sector_matrix_query(
    sector: str = "",
    regions: Optional[List[str]] = None,
    priority_tiers: Optional[List[str]] = None,
    capacity_tiers: Optional[List[str]] = None,
    min_lq: Optional[float] = None,
    sort_by: str = "fiscal_weighted_score",
    include_quotes: bool = False,
    include_non_industry: bool = False,
    limit: int = 31,
    offset: int = 0,
) -> str:
    """查询 31 省 × 18 十五五重点行业主口径矩阵（P1–P4/LQ/财力加权/国家侧重，默认 include_quotes=False，省级专项仅作证据角标）。"""
    return _dump(
        _get_engine().sector_matrix_query(
            sector=sector,
            regions=regions,
            priority_tiers=priority_tiers,
            capacity_tiers=capacity_tiers,
            min_lq=min_lq,
            sort_by=sort_by,
            include_quotes=include_quotes,
            include_non_industry=include_non_industry,
            limit=limit,
            offset=offset,
        )
    )


@mcp.tool(annotations=_READONLY_TOOL)
def sector_drilldown(
    view: str = "items",
    item_type: str = "all",
    sector: str = "",
    region: str = "",
    query: str = "",
    level: str = "",
    aggregate: bool = False,
    group_by: str = "region",
    exclude_incomplete_advice: bool = True,
    limit: int = 20,
    offset: int = 0,
) -> str:
    """深度钻取专栏(895)/重大工程(899)/攻关(24)、多层级记录(1,219)、32 区建议→纲要演进、五列穿透或非产业专题（支持 aggregate=True SQL 聚合）。"""
    return _dump(
        _get_engine().sector_drilldown(
            view=view,
            item_type=item_type,
            sector=sector,
            region=region,
            query=query,
            level=level,
            aggregate=aggregate,
            group_by=group_by,
            exclude_incomplete_advice=exclude_incomplete_advice,
            limit=limit,
            offset=offset,
        )
    )


@mcp.tool(annotations=_READONLY_TOOL)
def indicator_query(
    view: str = "records",
    canonical_id: str = "",
    region: str = "",
    doc_id: Optional[int] = None,
    level: str = "",
    category: str = "",
    query: str = "",
    limit: int = 25,
    offset: int = 0,
) -> str:
    """查询 635 条十五五量化指标、82 条央地分解链、国家 22 + 6 省 86 项十四五兑现闭环、115 份覆盖台账或 197 项标准口径目录。"""
    return _dump(
        _get_engine().indicator_query(
            view=view,
            canonical_id=canonical_id,
            region=region,
            doc_id=doc_id,
            level=level,
            category=category,
            query=query,
            limit=limit,
            offset=offset,
        )
    )


@mcp.tool(annotations=_READONLY_TOOL)
def macro_query(
    indicators: Optional[List[str]] = None,
    regions: Optional[List[str]] = None,
    freq: str = "annual",
    start_period: str = "",
    end_period: str = "",
    include_latest_progress: bool = True,
) -> str:
    """查询 15 区 × 33 项宏观统计年度/季度序列（留空 indicators 返回目录；硬顶 ≤4 区 × ≤5 指标；自动注入五经普与口径断点告警，null 严禁估算）。"""
    return _dump(
        _get_engine().macro_query(
            indicators=indicators,
            regions=regions,
            freq=freq,
            start_period=start_period,
            end_period=end_period,
            include_latest_progress=include_latest_progress,
        )
    )


@mcp.tool(annotations=_READONLY_TOOL)
def event_trace(
    view: str = "timeline",
    topic: str = "",
    layer: str = "",
    region: str = "",
    event_id: str = "",
    query: str = "",
    include_external_shock: bool = True,
    limit: int = 20,
    offset: int = 0,
) -> str:
    """追踪 A–E 分层政策动态事件、9 议题×4 阶段闭环矩阵（SQL 硬隔离 external_shock）、10 条惯例日历与季度简报，支持 plan_refs 重号消歧。"""
    return _dump(
        _get_engine().event_trace(
            view=view,
            topic=topic,
            layer=layer,
            region=region,
            event_id=event_id,
            query=query,
            include_external_shock=include_external_shock,
            limit=limit,
            offset=offset,
        )
    )


# ── Resources（精确 3 个只读资源 / URI 模板）──


@mcp.resource("tgp://meta/catalog")
def resource_catalog() -> str:
    """TheGreatPlan 全库体量、18 L1 行业目录、15 宏观区、9 议题与口径红线清单。"""
    return _dump(_get_engine().get_catalog())


@mcp.resource("tgp://doc/{doc_id}/outline")
def resource_doc_outline(doc_id: str) -> str:
    """单篇规划元数据（严分 release_date/sign_date/publish）、章条目录、同位链与口径告警。"""
    return _dump(_get_engine().get_doc_outline(doc_id))


@mcp.resource("tgp://region/{region_code}/dossier")
def resource_region_dossier(region_code: str) -> str:
    """单省/全国一站式档案（财力底盘、十五五文档清单、头部赛道、专栏工程密度与演进摘要）。"""
    return _dump(_get_engine().get_region_dossier(region_code))


# ── Prompts（精确 3 个专业工作流模板）──


@mcp.prompt()
def tgp_sector_penetration_brief(sector: str, region: str = "") -> str:
    """十五五重点行业「央地五列穿透 + 31 省 LQ×财力选址 + 专栏工程实证」投研简报工作流。"""
    reg_hint = f"（重点聚焦区域：{region}）" if region else ""
    return (
        f"请围绕「{sector}」赛道{reg_hint}，调用 TheGreatPlan MCP 产出可溯源的十五五政策穿透简报：\n\n"
        "执行步骤：\n"
        f"1. 调用 `sector_drilldown(view='vertical_chain', sector='{sector}')` 获取五列穿透概览、关联指标与宏观 ID。\n"
        f"2. 调用 `sector_matrix_query(sector='{sector}', sort_by='fiscal_weighted_score', limit=15)` 拉取头部省份 P1–P4、LQ 与财力加权排行。\n"
        f"3. 调用 `sector_drilldown(view='items', sector='{sector}', aggregate=True, group_by='region')` 统计 895 专栏与 899 重大工程的区域密度，再按需抽样原文。\n"
        "4. 调用 `indicator_query` 与 `macro_query` 核验量化约束与历史底座（严守五经普/口径断点/宁夏 null/海洋经济 LQ 分母等 `_warnings[]` 告警）。\n"
        "5. 输出结构化简报：国家定调 / 头部省份选址象限 / 专栏与重大工程实证 / 量化指标约束 / 口径边界提示（所有专业缩写附白话转译与相对 Deep Link）。"
    )


@mcp.prompt()
def tgp_province_compare(region_a: str, region_b: str, sector: str = "") -> str:
    """双省十五五产业定位、建议→纲要演进与宏观底盘横向对标工作流。"""
    sec_hint = f"（重点对比赛道：{sector}）" if sector else ""
    return (
        f"请横向对标「{region_a}」与「{region_b}」的十五五产业布局、演进力度与宏观财力底盘{sec_hint}：\n\n"
        "执行步骤：\n"
        f"1. 分别读取 Resource `tgp://region/{region_a}/dossier` 与 `tgp://region/{region_b}/dossier` 获取两省基础档案。\n"
        f"2. 调用 `sector_matrix_query(regions=['{region_a}', '{region_b}'], sector='{sector}', include_quotes=False)` 对比 P1–P4 梯队、预算占比、LQ 与财力加权得分。\n"
        f"3. 分别调用 `sector_drilldown(view='evolution', region='{region_a}')` 与 `region='{region_b}'` 对比建议→纲要扩写幅度与新增 L2 方向（若涉及新疆须按 `W_XJ_COMMUNIQUE_ONLY` 披露公报要点边界）。\n"
        f"4. 如两省在 15 宏观区内，调用 `macro_query(indicators=['gdp_total','gdp_growth','ind_va_growth'], regions=['{region_a}','{region_b}'])` 对标近 5 年宏观底盘（注明五经普与断点边界）。\n"
        "5. 输出双省对标表与差异化产业机会总结，所有结论附原文依据与 Deep Link。"
    )


@mcp.prompt()
def tgp_event_impact_assessment(topic_or_event: str) -> str:
    """政策动态事件影响评估、9 议题闭环检验与规划条文回溯工作流。"""
    return (
        f"请围绕「{topic_or_event}」，调用 TheGreatPlan MCP 完成政策动态影响评估与闭环检验：\n\n"
        "执行步骤：\n"
        f"1. 调用 `event_trace(view='timeline', query='{topic_or_event}')` 定位相关 A–E 层事件，对核心事件调用 `event_trace(view='detail', event_id=...)`。\n"
        "2. 调用 `event_trace(view='loop_board')` 核验关联议题在 proposal/policy/funding/data 四阶段的闭环灯态（严格留白为 null 不编造，且外部冲击事件严禁计入国内闭环）。\n"
        "3. 根据事件 `decisions[].links.plan_refs` 中解析出的 `resolved_article_idx`（注意 `W_ARTICLE_NUM_AMBIGUOUS` 重号提示），调用 `plan_get_articles` 回溯规划原文。\n"
        "4. 如涉及未来节点，调用 `event_trace(view='calendar')` 标注历年惯例预排窗口（明示非既成事实）。\n"
        "5. 输出评估简报：事件核心部署（分列 date_start/date_end/release_date） / 规划条文承接 / 四阶段闭环状态 / 宏观与行业映射 / 风险与口径边界。"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TheGreatPlan MCP Server")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="MCP transport protocol (default: stdio)",
    )
    args = parser.parse_args(argv)
    mcp.run(transport=args.transport)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
