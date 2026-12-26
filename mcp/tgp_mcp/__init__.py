"""TheGreatPlan 五年规划通本地只读 MCP 引擎包。"""

from __future__ import annotations

import importlib
from typing import Any

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "DEFAULT_DB_PATH",
    "build_index",
    "TheGreatPlanEngine",
]


def __getattr__(name: str) -> Any:
    if name in ("DEFAULT_DB_PATH", "build_index"):
        mod = importlib.import_module(".build_index", __name__)
        return getattr(mod, name)
    if name == "TheGreatPlanEngine":
        mod = importlib.import_module(".engine", __name__)
        return mod.TheGreatPlanEngine
    raise AttributeError(f"module 'tgp_mcp' has no attribute {name!r}")
