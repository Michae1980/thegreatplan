"""TheGreatPlan（五年规划通）MCP + Skill 自包含多端安装器。

支持为 Antigravity（一键安装 Plugin 一体包）以及 Claude Code / Cursor / Codex /
Claude Desktop / 通用 MCP 客户端输出或安装配置。

仓库内模板文件不含本机绝对路径；仅在本脚本运行写入或打印时动态解析当前路径。
绝不读写 ~/.gemini/config/config.json。
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

MCP_DIR = Path(__file__).resolve().parent
SITE_ROOT = MCP_DIR.parent
PLUGIN_SRC = MCP_DIR / "plugin"
SKILL_SRC = MCP_DIR / "skills" / "thegreatplan-research" / "SKILL.md"
DEFAULT_DB = MCP_DIR / "data" / "thegreatplan_mcp.db"
DEFAULT_AGY_TARGET = Path.home() / ".gemini" / "config" / "plugins" / "thegreatplan"
DEFAULT_CLAUDE_SKILL = Path.home() / ".claude" / "skills" / "thegreatplan-research" / "SKILL.md"
PLUGIN_NAME = "thegreatplan"


def _resolve_python(explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    candidates.extend(
        [
            SITE_ROOT / ".venv" / "bin" / "python",
            MCP_DIR / ".venv" / "bin" / "python",
            Path(sys.executable),
        ]
    )

    for py in candidates:
        if not py.is_file():
            continue
        chk = subprocess.run(
            [str(py), "-c", "import mcp; print('OK')"],
            capture_output=True,
            text=True,
        )
        if chk.returncode == 0:
            # 必须使用 os.path.abspath 保留 .venv 软链接路径，避免 resolve() 退回 base python
            return Path(os.path.abspath(py))
    raise RuntimeError("未找到已安装 mcp SDK 的 Python 解释器，请先创建 .venv 并安装 mcp>=1.0.0。")


def _ensure_index(dry_run: bool) -> None:
    if DEFAULT_DB.is_file():
        return
    if not (SITE_ROOT / "data" / "plans.json").is_file():
        raise FileNotFoundError(
            f"未找到索引库 {DEFAULT_DB}，且上级目录无 data/plans.json 可供构建。"
        )
    if dry_run:
        return
    if str(MCP_DIR) not in sys.path:
        sys.path.insert(0, str(MCP_DIR))
    build_index_mod = importlib.import_module("tgp_mcp.build_index")

    builder = getattr(build_index_mod, "build_index", None)
    if not callable(builder) and callable(build_index_mod):
        builder = build_index_mod
    if callable(builder):
        params = inspect.signature(builder).parameters
        if "out_path" in params:
            summary = builder(out_path=DEFAULT_DB)
        elif "db_path" in params:
            summary = builder(db_path=DEFAULT_DB)
        else:
            summary = builder()
    elif callable(getattr(build_index_mod, "main", None)):
        summary = build_index_mod.main([])
    else:
        raise RuntimeError("tgp_mcp.build_index 缺少可调用的 build_index 或 main 入口。")

    if isinstance(summary, dict):
        docs = summary.get("documents", "?")
        arts = summary.get("articles", "?")
        db_out = summary.get("db_path", str(DEFAULT_DB))
        print(f"[thegreatplan-mcp] 已自动构建索引库: {docs} 篇 / {arts} 条 -> {db_out}", file=sys.stderr)
    else:
        print(f"[thegreatplan-mcp] 已自动构建索引库 -> {DEFAULT_DB}", file=sys.stderr)


def _render_mcp_config(py_exec: Path, server_entry: Path) -> str:
    tpl = (PLUGIN_SRC / "mcp_config.json.template").read_text(encoding="utf-8")
    rendered = (
        tpl.replace("{{TGP_PYTHON}}", str(py_exec))
        .replace("{{TGP_MCP_SERVER}}", str(server_entry))
    )
    json.loads(rendered)
    return rendered


def _install_antigravity(py_exec: Path, server_entry: Path, dest: Path, dry_run: bool) -> dict:
    expanded = dest.expanduser()
    if expanded.is_symlink():
        raise RuntimeError(f"目标路径是符号链接，已中止以防误改: {expanded}")
    target = expanded.resolve()
    if target.is_symlink():
        raise RuntimeError(f"目标路径是符号链接，已中止以防误改: {target}")

    existing_manifest = target / "plugin.json"
    if existing_manifest.is_symlink():
        raise RuntimeError(f"目标清单文件是符号链接，已中止以防误改: {existing_manifest}")
    if existing_manifest.is_file():
        meta = json.loads(existing_manifest.read_text(encoding="utf-8"))
        if meta.get("name") != PLUGIN_NAME:
            raise RuntimeError(f"目标目录已存在其他插件 ({meta.get('name')})，已中止。")

    skill_dest = target / "skills" / "thegreatplan-research"
    skill_file = skill_dest / "SKILL.md"
    for p in (target / "mcp_config.json", skill_dest, skill_file):
        if p.is_symlink():
            raise RuntimeError(f"目标内部路径是符号链接，已中止以防误改: {p}")

    rendered_cfg = _render_mcp_config(py_exec, server_entry)
    files = [
        str(target / "plugin.json"),
        str(target / "mcp_config.json"),
        str(skill_file),
    ]
    if not dry_run:
        skill_dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PLUGIN_SRC / "plugin.json", target / "plugin.json")
        (target / "mcp_config.json").write_text(rendered_cfg, encoding="utf-8")
        shutil.copy2(SKILL_SRC, skill_file)

    return {
        "target": "antigravity",
        "dry_run": dry_run,
        "dest": str(target),
        "python": str(py_exec),
        "server": str(server_entry),
        "files": files,
        "next_step": "在 Antigravity 的 Customizations / Plugins 页面启用 thegreatplan 插件（首次新建目录若未显示请重启一次）。",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install or render TheGreatPlan MCP + Skill configs for any AI agent."
    )
    parser.add_argument(
        "--target",
        choices=("antigravity", "claude-code", "cursor", "codex", "claude-desktop", "print-json"),
        default="antigravity",
        help="Target AI agent/client (default: antigravity)",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="Install directory override (for --target antigravity)",
    )
    parser.add_argument(
        "--python",
        default=None,
        help="Explicit Python executable with mcp installed",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Copy SKILL.md into target skill directory when supported (e.g. claude-code)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview without writing files or building index",
    )
    args = parser.parse_args(argv)

    py_exec = _resolve_python(args.python)
    server_entry = Path(os.path.abspath(MCP_DIR / "server.py"))
    if not server_entry.is_file():
        raise FileNotFoundError(f"缺少 MCP 入口脚本: {server_entry}")
    _ensure_index(dry_run=args.dry_run)

    if args.target == "antigravity":
        result = _install_antigravity(
            py_exec,
            server_entry,
            args.dest or DEFAULT_AGY_TARGET,
            dry_run=args.dry_run,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    rendered_json = _render_mcp_config(py_exec, server_entry)
    if args.target == "print-json":
        print(rendered_json)
        return 0

    if args.target == "claude-code":
        print("# 1. 添加 MCP（任选其一：写入项目 .mcp.json，或执行下列 CLI）")
        print(f'claude mcp add --transport stdio thegreatplan -- "{py_exec}" "{server_entry}"')
        print("\n# .mcp.json 片段：")
        print(rendered_json)
        if args.apply and not args.dry_run:
            if DEFAULT_CLAUDE_SKILL.is_symlink() or DEFAULT_CLAUDE_SKILL.parent.is_symlink():
                raise RuntimeError(f"目标 Skill 路径是符号链接，已中止以防误改: {DEFAULT_CLAUDE_SKILL}")
            DEFAULT_CLAUDE_SKILL.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SKILL_SRC, DEFAULT_CLAUDE_SKILL)
            print(f"\n# 2. 已复制 Skill 至: {DEFAULT_CLAUDE_SKILL}")
        else:
            print(
                f"\n# 2. Skill（加 --apply 自动复制）：{SKILL_SRC} -> ~/.claude/skills/thegreatplan-research/SKILL.md"
            )
        return 0

    if args.target == "cursor":
        print("# 将以下内容合并至 ~/.cursor/mcp.json 或项目 .cursor/mcp.json：")
        print(rendered_json)
        print(f"\n# 配套 Skill SOP（可放入 .cursor/rules/）：{SKILL_SRC}")
        return 0

    if args.target == "codex":
        print("# 将以下内容追加至 ~/.codex/config.toml：")
        print("[mcp_servers.thegreatplan]")
        print(f'command = "{py_exec}"')
        print(f'args = ["{server_entry}"]')
        print('env = { TGP_DB_READONLY = "true" }')
        print(f"\n# 配套 Skill 文件：{SKILL_SRC}")
        return 0

    if args.target == "claude-desktop":
        print("# 将以下 mcpServers.thegreatplan 合并至 Claude Desktop 配置文件（claude_desktop_config.json）：")
        print(rendered_json)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
