---
name: thegreatplan-research
description: >-
  当用户询问中国五年规划（十～十五五、中央建议、国家纲要、国家与省级专项规划及省级纲要/建议）、
  十五五 18 大重点行业与 68 细分赛道、31 省产业布局与政策区位商（LQ）/财政承载力/国家点名与牌照、
  895 处官方专栏与 899 项重大工程、32 区「建议→纲要」演进增量、635 项量化指标与十四五兑现闭环、
  15 区宏观统计序列，或 A–E 五层政策动态与 9 议题红绿灯闭环穿透时触发。
  必须优先协同调用 thegreatplan 连接器（MCP）的 7 个只读工具（plan_search / plan_get_articles /
  sector_matrix_query / sector_drilldown / indicator_query / macro_query / event_trace）核实原文与数据依据。
---

# 五年规划通（TheGreatPlan）查证、转译与口径红线协同 SOP

本技能与 `thegreatplan` 连接器（TheGreatPlan MCP Server）配套使用，建议同时启用：MCP 提供毫秒级本地 SQLite/FTS5 只读检索、16KB 防爆窗熔断、结构化 `_warnings[]` 硬门禁与相对 Deep Link；本技能固化调用起手式、前台白话转译规范、10 条不可违背的口径与隐私红线，以及跨插件/工作流轻编排方法。

若 `thegreatplan` 连接器不可用或返回需要授权，停止重试，告知用户先启用 `thegreatplan` 插件。严禁凭记忆编造文号、章条、量化目标、兑现率或政策日期；本地库未收录内容一律标注「本地规划库未收录，待核实」。

---

## 一、7 个只读工具调用起手式（+ 3 Resources / 3 Prompts）

遵循「结构化优先、两段式精读、先聚合再抽样」三原则，避免一次倾泻全文或大宽表：

1. **`plan_search` → `plan_get_articles`（两段式查证防爆窗）**
   - 先用 `plan_search` 检索（默认 `cycle=""` 查全期，聚焦十五五传 `cycle="15th"`，支持 `level` / `region` / `department` / `scope` 过滤），获取候选 `doc_id`、命中摘要与章条位序；再用 `plan_get_articles` 分页精读原文（默认 `limit=4`，硬顶 `8`，单条超长可传 `char_offset` 分页）。
   - **位序路由铁律**：`plan_get_articles` 默认 `seq_mode="idx"`（1-based 位序，`sectors` / `indicators` / `doc_links` 均按 `article_idx` 对齐）；若沿 `events.plan_refs` 按编号条号回溯，传 `seq_mode="num"`，命中重号时按返回 `kind`（`head` 大标题 vs `article` 编号条款）核对。
2. **`sector_matrix_query`（18 行业 × 31 省评估与多省对标）**
   - 组合使用 `sector`、`regions`（如 `regions=["GD", "ZJ"]` 双省对标或单省画像）、`priority_tiers`、`capacity_tiers`、`min_lq`、`sort_by` 筛选 558 评估单元；默认 `include_quotes=False`、`include_non_industry=False`，先锁定目标省/行业再按需取原文引语，严禁一次拉全量 558 单元。
3. **`sector_drilldown`（专栏 / 重大工程 / 攻关 / 演进 / 五列穿透 / 非产业专题）**
   - 按 `view` 切换 5 种钻取视图：`items`（配合 `item_type="all" | "policy_column" | "major_project" | "tech_tackling"` 查 895 专栏 / 899 重大工程 / 24 科技攻关）、`records`（1,219 条多层级行业记录）、`evolution`（全国 + 31 省建议→纲要演进）、`vertical_chain`（行业五列穿透概览与关联指标/宏观 ID）、`non_industry`（非产业专题与未映射余量）。
   - **先聚合后抽样**：跨省统计优先传 `aggregate=True` 与 `group_by`（如 `group_by="region"`）获取 SQL 分组计数排行，再针对重点省/行业抽样逐字引语。
4. **`indicator_query`（量化指标、央地分解、十四五兑现与标准口径）**
   - 按 `view` 切换 5 种视图：`records`（635 条已核验指标）、`decomposition`（82 条央地分解链）、`closures`（国家 22 项 + 6 省 86 项十四五→十五五兑现率）、`coverage`（115 份纲要与专项指标覆盖台账）、`canonical`（197 项标准口径目录）。
5. **`macro_query`（15 区宏观时间序列与最新进展联查）**
   - 留空 `indicators` 时返回 15 区 × 33 项指标目录；单次查询严格控制在 `≤4 区 × ≤5 指标`；需年度+季度合并（`freq="both"`）时自动收窄至近 5 年；默认 `include_latest_progress=True` 返回开局进展。
6. **`event_trace`（A–E 动态、事件详情穿透、9 议题闭环、日历与简报）**
   - 按 `view` 切换 5 种视图：`timeline`（37 条 A–E 分层事件时间轴）、`detail`（单事件决策及 `decisions[].links.plan_refs` 穿透与重号消歧）、`loop_board`（9 项跨行业议题 × 4 阶段红绿灯，严分 `acted` 发文件与 `confirmed` 数据印证 / `diverged` 背离）、`calendar`（10 项年度惯例日历模板）、`briefs`（季度复盘简报归档）。
7. **辅助 Resources 与 Prompts**
   - 快速摸底全局目录、单篇大纲或单省综合档案时，可直接读取 `tgp://meta/catalog`、`tgp://doc/{doc_id}/outline`、`tgp://region/{region_code}/dossier`。
   - 行业穿透简报、双省对标、政策事件影响评估三类高频任务，可直接套用预置 Prompts：`tgp_sector_penetration_brief`、`tgp_province_compare`、`tgp_event_impact_assessment`。

---

## 二、前台白话转译与溯源输出规范

面向读者呈现分析结论时，**不得裸抛内部代号**，须按以下工作台前端口径完成白话转译（必要时可括注代号便于回查）：

| 维度 | 内部代号 | 前台白话转译 | 含义说明 |
| :--- | :--- | :--- | :--- |
| **省内产业梯队** | `P1` / `P2` / `P3` / `P4` | **核心支柱** / **重点培育** / **协同配套** / **泛化/未展开** | 省内规划部署权重的第一至第四梯队 |
| **省域财力承载** | `T1` / `T2` / `T3` / `T4` | **头部财力** / **经济大省** / **区域中坚** / **特色承载** | 基于 2025 年官方 GDP 与财政实力的落地承载力分档 |
| **政策区位商** | `policy_lq`（`LQ`） | **政策超配 X.X 倍** | 该省某行业省内占比相对全国均值的倍数（如 `LQ=1.6` 译作「政策超配 1.6 倍」） |
| **国家侧重三层** | `L-N1` / `L-N3` / `L-N2` / `NONE` | **国家点名** / **国家牌照** / **区域战略** / **无显性背书** | `L-N1` 国家纲要/专项直接点名；`L-N3` 国家级集群或示范区牌照；`L-N2` 京津冀/长三角/成渝等区域战略覆盖 |

**强制溯源要求**：
- 每条核心论断必须附逐字原文引语（`quote`）、文档编号/章条定位，以及 MCP 返回的 URL 编码相对 Deep Link（如 `?doc=2`、`?mode=sectors&sec=...`、`?mode=macro&mreg=GD&mind=...`、`?mode=events&ev=...`；仅当用户配置 `TGP_SITE_BASE_URL` 环境变量时才会带完整站点前缀）。
- 严格区分规划正文（法定/正式政策依据）与官方解读/图解（释义辅助参考）。

---

## 三、10 条口径与隐私红线（与 MCP `_warnings[]` 硬联动）

MCP 引擎已将客观可判定的数据约束固化在返回体顶层 `_warnings[]`（`{code, severity, message, evidence_ref}`）与 SQL 硬过滤中。**凡返回体包含 `_warnings[]`，必须向用户完整转达，绝不允许淡化或省略**：

1. **五经普 GDP 修订红线（`W_5TH_ECON_CENSUS`）**
   - 凡展示 `gdp_total`、`gdp_growth`、`gdp_per_capita`、`tertiary_share` 或跨越 2023/2024 年的宏观序列，或命中 `evt-2024-gdp-revision`，必须明确提示「2024 年起采用第五次全国经济普查修订口径，2023 年前后数据不可直接比较」并引用 `evt-2024-gdp-revision`。
2. **宏观断点与空缺禁估算（`W_MACRO_CALIBER_BREAK`）**
   - 如实披露各指标 `caliber_breaks`（如 `fai_growth` 2011 年口径调整、`unemployment_rate` 2020/2021 口径变化、`pm25_avg` 337→339 城扩围、`clean_energy_share` 口径宽于非化石能源等）。
   - 对返回 `null` 的年份或缺失项**严禁插值、平滑或估算补齐**；如因研究需要做缺口测算，必须单列标注「AI 推理」并完整写出依据与算式。
3. **宁夏 2025 财政支出 `null`（`W_NX_FISCAL_NULL`）**
   - 宁夏 `fiscal_exp_2025_yi` 为 `null`、`fiscal_exp_status` 为「待核实」。严禁估算、推算或用自治区本级预算数替代全区决算数，必须如实披露「待核实」。
4. **新疆建议侧「公报要点」口径（`W_XJ_COMMUNIQUE_ONLY`）**
   - 新疆十五五建议（`doc_id=228`）为 `communique_summary`（公报要点而非全文），`sector_drilldown(view="evolution")` 聚合排行默认 `exclude_incomplete_advice=True` 将新疆单列。做跨省演进增幅对比时，严禁将新疆（17.52×）与全本省份等权排名。
5. **陕西无省级专项全本（`W_SN_NO_PROVINCIAL_SPECIAL`）**
   - 十五五省级专项当前覆盖 `30/31` 省区，陕西经核查无公开发布的十五五省级专项全本。查询陕西或对比 31 省专项密度时必须主动披露该缺口，严禁以新闻通稿或二手摘要冒充全文。
6. **公报删减版 & `doc_id=13` 状态拆解（`W_DOC13_STALE_PENDING_OCR` / `W_ABRIDGED_SOURCE`）**
   - `doc_id=13`（粤府〔2026〕85号）经编译期覆写为 `ocr_done_indicators_pending`：**全文已完成 OCR 入库可正常检索，但量化指标尚未抽取**，不可误判为「缺原文」，也不可假定其指标已完备。
   - 涉及 26 篇公报删减/OCR 版与 6 篇 `omitted` 文档做跨期词频、篇幅或指标完备性对比前，须先披露删减边界。另全库 `doc_id` 1..258 缺 `62`（共 257 篇），查 `doc_id=62` 返回 `not_found` 属正常库况。
7. **`external_shock` 外部冲击窄带隔离（`W_EXTERNAL_SHOCK_ISOLATED`）**
   - `is_external_shock=1` 的事件（如 `GLOBAL` / FOMC 议息）在 `loop_board` 与国内统计中已被 SQL 硬隔离，在 `timeline` 中标为 `scope="external_shock_band"`。分析时仅作外部宏观背景变量讨论，**严禁计入国内 9 议题闭环或国内政策落地进展**。
8. **惯例日历 / 三日期分离 / 留白格与重号引文（`W_CALENDAR_CONVENTION` / `W_ARTICLE_NUM_AMBIGUOUS`）**
   - 凡 `is_projected_calendar: true` 或 `status: "planned"` 的节点，必须标注「历年惯例，以当年官方发布为准」，严禁把预期排期当成已落地事实。
   - **三日期严格分离（绝无 `pass_date` 字段）**：`plans` 分列 `release_date`（发布日）/ `sign_date`（印发/签发日）/ `publish`（公开/来源日期）；`events` 分列 `date_start`（召开/起始日）/ `date_end`（结束/通过日）/ `release_date`（发布日）。引用日期时按真实字段区分，不得混用或杜撰。
   - 9 议题 × 4 阶段中 6/36 未取证留白格返回 `null`，严禁脑补状态；当 `events.plan_refs` 触发 `W_ARTICLE_NUM_AMBIGUOUS` 重号告警时，核对返回候选列表（优先 `kind="head"`）后再引用。
9. **行业评分边界与海洋经济限定分母（`W_MARINE_LQ_DENOM`）**
   - 行业矩阵主口径仅计 558 个省×行业评估单元；`unmapped_industry_residual`（51 条）与 `non_industry_topics`（6 项）标记 `scoring_excluded: true`，省级专项仅作 `evidence_richness` 角标——**严禁混入省内 `Σw=100%` 权重**。
   - `marine_econ`（海洋经济）标记 `regionally_bounded: true`，仅面向涉海省域计算，跨省比较政策超配倍数（LQ）时必须说明分母限定边界。
10. **运维禁令与零绝对路径隐私**
    - MCP 全程以 `mode=ro` 只读打开，零磁盘写入、零公网抓取。
    - **严禁运行已废弃的旧脚本 `scripts/parse_corpus.py`**（仅涵盖早期 66 份文本，重跑会破坏当前 257 份主库）。
    - 禁止通过 Agent 直接手写修改 `data/*.json`；任何正式数据增补必须经官网直链逐字 `quote` 核验并通过 `scripts/validate_sectors.py` 与 `scripts/validate.py` 门禁。
    - 对外输出的配置模板、说明文档、研究摘要与代码片段不得泄露本机用户主目录绝对路径（含 macOS / Linux / Windows 本地绝对路径），统一使用 `~`、占位符或相对路径。

---

## 四、多插件与跨工作流轻编排协同指南

保持 `thegreatplan` 本身零跨仓代码耦合，在 Skill 层按场景做轻编排联动：

- **联动 `finlex`（政策方向 → 财税法合规定性）**：先由 `thegreatplan` 锁定「两重/两新」、超长期特别国债、专项规划与资金去向，再调用 `finlex_search`、`finlex_get_articles` 与 `finlex_verify_citations` 核查政府补助（CAS 16）、收入确认（CAS 14）、研发加计扣除与审计依据，贯通「顶层规划 → 资金项目 → 财税法规」。
- **联动 `companyresearch` / `company-researcher`（政策顺风度 × 个股基本面）**：按 `gbt4754_sections`、18 L1 / 68 L2 赛道及公司核心产能/营收省份，调用 `sector_matrix_query`、`sector_drilldown`、`macro_query` 与 `event_trace`，核验核心省份是否列为 `P1 核心支柱`、有无 `L-N1/L-N3` 国家点名/牌照、对应议题是「绿灯印证（`confirmed`）」还是「红灯背离（`diverged`）」，严分 `acted`（发文件）与 `confirmed`（基本面兑现）并对照既有证伪条件预警。
- **联动 `quantlab`（宏观/行业政策因子 × 量化复盘）**：将 `thegreatplan` 的行业政策超配度、T1/T2 财力加权热度、9 议题闭环灯态与 15 区宏观景气作为政策情景标签，输入 `quantlab` 因子筛选、仓位风控或决策复盘。
- **联动 `shanghai-industry-db`（政策强度 × 一二级产业估值锚）**：以 `gbt4754_sections` 与 `thegreatplan` 十五五重点行业/上海及长三角布局为锚，对接 `shanghai-industry-db` 的产业细分数据与估值分位，交叉验证政策催化是否已被估值充分计价。
- **联动 `industry-research`（行业研究政策底盘替代泛网检索）**：在行业研究的「政策环境、供给约束与景气判断」章节，优先用 `sector_matrix_query` + `sector_drilldown` + `indicator_query` + `event_trace` 产出 31 省 LQ/财力象限、895 专栏/899 工程密度、量化目标与闭环状态。
- **联动 `research-verifier`（研报红队事实与口径质检）**：复核阶段提取报告中全部五年规划措辞、量化目标、十四五兑现率、宏观增速与政策日期，经本 MCP 逐条核验；凡遗漏五经普警示、把惯例日历当事实、混入 `external_shock` 或估算宁夏财政支出者直接红牌拦截。
