# 五年规划通（TheGreatPlan）MCP + Skill 自包含包（`mcp/`）

本目录集中存放 **五年规划通（TheGreatPlan）** 的完整只读 MCP Server、SQLite External-Content FTS5 索引构建器、通用 Agent Skill、Antigravity Plugin 模板、多端安装脚本与自动化测试。其他 AI Agent 或开发者只需阅读本目录即可完成理解、验证或一键自装，无需修改原静态站点与数据资产。

## 目录结构

```text
mcp/
├── README.md                              # 本说明文档
├── pyproject.toml                         # PEP 621 包元数据（仅依赖 mcp>=1.0.0，Python >=3.10）
├── server.py                              # MCP Server 入口（STDIO 默认 / --transport streamable-http，日志走 stderr）
├── install.py                             # 零硬编码路径多端安装与配置生成脚本（6 端支持）
├── tgp_mcp/
│   ├── __init__.py
│   ├── synonyms.py                        # 32 区中文↔两位码归一化、期次/简称（两重/两新/AI+/行业别名）与条号辅助
│   ├── build_index.py                     # 零第三方依赖 SQLite（12 关系表 + 2 FTS5）离线原子编译器
│   └── engine.py                          # 只读查询、16KB 硬熔断、10 条口径 _warnings[] 注入与相对 Deep Link 生成
├── skills/
│   └── thegreatplan-research/
│       └── SKILL.md                       # 通用 Agent Skill（7 Tools 起手式、白话转译、10 条口径红线与跨插件轻编排）
├── plugin/
│   ├── plugin.json                        # Antigravity Plugin 清单（五年规划通 · TheGreatPlan）
│   └── mcp_config.json.template           # 通用 MCP 配置模板（{{TGP_PYTHON}} / {{TGP_MCP_SERVER}}，零本机绝对路径）
├── tests/
│   └── test_mcp_server.py                 # 单元测试 + 真实 STDIO JSON-RPC 握手 + 10 条口径红线与隐私回归测试
└── data/                                  # git-ignored（*.db）
    └── thegreatplan_mcp.db                # 编译后的单文件 SQLite + External-Content FTS5 索引库
```

## 暴露的 MCP 原语（7 Tools + 3 Resources + 3 Prompts）

### Tools（7 个只读工具，统一带 `_warnings[]` 与 16KB 硬熔断）

| Tool 名称 | 核心职责 | 关键参数与防爆窗 |
| :--- | :--- | :--- |
| `plan_search` | 257 篇规划全文与元数据检索（默认 `cycle=""` 查全期，可按期次/层级/地区/部委过滤） | FTS5 `trigram` + 别名扩展；返回候选摘要与相对 Deep Link `?doc={id}` |
| `plan_get_articles` | 两段式章条精读、L1–L5 衔接追链、跨期同位与官方解读 | 默认 `seq_mode="idx"`、`limit=4`（硬顶 `8`），单条支持 `char_offset` 分页；`seq_mode="num"` 重号显标 `kind` |
| `sector_matrix_query` | 18 行业 × 31 省主口径矩阵筛选与多省对标（`sector` / `regions` / `priority_tiers` / `capacity_tiers` / `min_lq` / `sort_by`） | 默认 `include_quotes=False`、`include_non_industry=False`；宁夏保留 `fiscal_exp_2025_yi: null` + `W_NX_FISCAL_NULL` |
| `sector_drilldown` | 按 `view`（`items` / `records` / `evolution` / `vertical_chain` / `non_industry`）钻取专栏/工程/攻关、演进与五列穿透 | `view="items"` 支持 `item_type`（`all` / `policy_column` / `major_project` / `tech_tackling`）与 `aggregate=True` + `group_by`；`evolution` 默认 `exclude_incomplete_advice=True` 单列新疆 |
| `indicator_query` | 按 `view`（`records` / `decomposition` / `closures` / `coverage` / `canonical`）查 635 指标、82 分解链、十四五兑现、115 覆盖台账与 197 标准口径 | 披露陕西无省级专项全本（`30/31`，`W_SN_NO_PROVINCIAL_SPECIAL`）与 `doc_id=13` `ocr_done_indicators_pending` |
| `macro_query` | 15 区 × 33 指标宏观年度/季度序列与最新进展（留空 `indicators` 返回目录） | 硬顶 `≤4 区 × ≤5 指标`、`freq="both"` 收窄近 5 年；自动注入五经普 `W_5TH_ECON_CENSUS` 与断点 `W_MACRO_CALIBER_BREAK`，空缺一律 `null` |
| `event_trace` | 按 `view`（`timeline` / `detail` / `loop_board` / `calendar` / `briefs`）追踪 A–E 动态、决策穿透、9 议题闭环、惯例日历与简报 | `loop_board` SQL 硬隔离 `external_shock`；惯例日历标 `is_projected_calendar: true` + `W_CALENDAR_CONVENTION` |

### Resources（3）

- `tgp://meta/catalog` — 六大数据资产规模、32 区 / 18 行业 / 9 议题 / 15 宏观区枚举与全局已知口径边界
- `tgp://doc/{doc_id}/outline` — 单篇规划元数据（三日期分离 `release_date` / `sign_date` / `publish`）、章节目录、L1–L5 衔接邻居与跨期同位链
- `tgp://region/{region_code}/dossier` — 单省综合档案（2025 GDP/财政承载、P1 支柱行业、建议→纲要演进、已收规划与宏观进展，兼容 `GD` / `广东`）

### Prompts（3）

- `tgp_sector_penetration_brief` — 行业政策穿透简报（顶层定位 → 31 省 LQ/财力象限 → 专栏与重大工程 → 量化目标与宏观验证 → 议题闭环）
- `tgp_province_compare` — 双省产业承载力与 18 行业布局对标（GDP/财政底盘 → 占比与 LQ 差值 → 国家点名/牌照 → 演进与工程差异）
- `tgp_event_impact_assessment` — 政策事件 5 列穿透影响评估（事件定性 → 规划衔接 → 部委细则与资金 → 受益行业/省/工程 → 宏观印证或红灯背离）

## 快速开始

### 1. 准备 Python 环境（仓库根目录执行一次）

```bash
python3 -m venv .venv
.venv/bin/pip install "mcp>=1.0.0"
```

### 2. 编译 SQLite FTS5 索引库（每次 `data/*.json` 更新后执行）

```bash
cd mcp
../.venv/bin/python -m tgp_mcp.build_index
```

> 索引库原子写入 `mcp/data/thegreatplan_mcp.db`（已被 `.gitignore` 忽略），对原 `data/`、`site/` 与 `scripts/` 零修改。**严禁运行仓库内已废弃的旧 `scripts/parse_corpus.py`。**

### 3. 运行自动化测试与原库门禁校验

```bash
# 运行 MCP 单测、真实 STDIO 握手、10 条口径红线与隐私扫描
cd mcp
../.venv/bin/python -m unittest discover -s tests -p "test_mcp_server.py" -v

# 验证 thegreatplan 原有数据与静态站契约零破坏
cd ..
python3 scripts/validate.py
```

### 4. 一键安装到 6 类 AI 客户端

```bash
cd mcp

# 1) Antigravity（安装 Plugin 一体包至 ~/.gemini/config/plugins/thegreatplan/）
../.venv/bin/python install.py --target antigravity

# 2) Claude Code（输出 .mcp.json + CLI；加 --apply 自动复制 SKILL.md 至 ~/.claude/skills/）
../.venv/bin/python install.py --target claude-code --apply

# 3) Cursor（输出 ~/.cursor/mcp.json 片段与 Skill 路径）
../.venv/bin/python install.py --target cursor

# 4) Codex（输出 ~/.codex/config.toml 片段与 Skill 路径）
../.venv/bin/python install.py --target codex

# 5) Claude Desktop（输出 claude_desktop_config.json 片段）
../.venv/bin/python install.py --target claude-desktop

# 6) 通用标准 JSON（可重定向或粘贴到任意 MCP 客户端）
../.venv/bin/python install.py --target print-json
```

常用参数：`--dry-run`（仅预览不落盘、不触发建库）、`--dest <dir>`（覆盖 Antigravity 插件安装目录）、`--python <path>`（显式指定已装 `mcp` 的 Python 解释器）。

> 说明：`install.py` 绝不读写 `~/.gemini/config/config.json`，并会自动校验符号链接与同名插件冲突。安装至 Antigravity 后，请在 **Customizations / Plugins** 页面开启 `thegreatplan`（首次新建目录若未显示请重启一次）。

## 跨电脑 / 独立移植

直接拷贝整个 `mcp/` 目录（连同已编译的 `mcp/data/thegreatplan_mcp.db`）到目标机器，无需携带完整 `thegreatplan` 数据仓库：

```bash
cd mcp
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python install.py --target print-json
```

如需通过 HTTP 接入 Dify / n8n 等工作流平台：

```bash
../.venv/bin/python server.py --transport streamable-http
```

## 环境变量、并发安全与口径边界

- `TGP_DB_READONLY`（默认 `true`）：以 SQLite 只读 URI（`file:...?mode=ro`）打开索引库，支持多 Agent / 多会话并发读取且零写盘。
- `TGP_DB_PATH`（可选）：自定义 SQLite 索引库文件路径。
- `TGP_SITE_BASE_URL`（可选）：未设置时 Deep Link 仅输出 URL 编码的相对 query 串（如 `?doc=2`、`?mode=sectors&sec=...`）；设置本地或线上站点地址后自动拼前缀。
- 仓库内全部模板、Skill 与文档均不含本机绝对路径；仅在运行 `install.py` 时动态解析本地路径（使用 `os.path.abspath` 保留 `.venv` 软链）。
- 10 条核心口径与隐私红线（五经普 GDP 修订、宏观断点禁估算、宁夏财政 `null`、新疆公报要点、陕西无省级专项、`doc_id=13` 与公报删减版、`external_shock` 隔离、惯例日历与三日期分离、行业评分边界、运维禁令）由 `engine.py` `_warnings[]` 与 `skills/thegreatplan-research/SKILL.md` 双层共同把关。
