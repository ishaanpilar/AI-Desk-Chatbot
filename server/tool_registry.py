"""
tool_registry.py — Auto-discovers execution scripts and registers them as
Claude tool_use definitions.

Each script in execution/ is expected to expose a MODULE_TOOL_DEF dict at
module level describing its Claude tool schema, OR we fall back to a minimal
auto-generated definition from the argparse --help output.
"""

import importlib.util
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

EXECUTION_DIR = Path(__file__).parent / "execution"


def _load_tool_def_from_module(script_path: Path) -> dict[str, Any] | None:
    """
    Try to import the script and read its TOOL_DEF module-level constant.
    Returns None if not present or import fails.
    """
    try:
        spec = importlib.util.spec_from_file_location(script_path.stem, script_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        tool_def = getattr(mod, "TOOL_DEF", None)
        if isinstance(tool_def, dict):
            return tool_def
    except Exception as e:
        logger.debug(f"Could not import {script_path.name} for TOOL_DEF: {e}")
    return None


def load_all_tools() -> list[dict[str, Any]]:
    """
    Scan execution/ for *.py files and return a list of Claude tool definitions.
    Each definition follows the Anthropic tool_use schema:
      {
        "name": "get_weather",
        "description": "...",
        "input_schema": { "type": "object", "properties": {...}, "required": [...] }
      }
    """
    if not EXECUTION_DIR.exists():
        logger.warning(f"Execution directory not found: {EXECUTION_DIR}")
        return []

    tools: list[dict[str, Any]] = []
    for script_path in sorted(EXECUTION_DIR.glob("*.py")):
        tool_def = _load_tool_def_from_module(script_path)
        if tool_def:
            tools.append(tool_def)
            logger.debug(f"Registered tool: {tool_def.get('name', script_path.stem)}")
        else:
            logger.warning(
                f"No TOOL_DEF in {script_path.name} — skipping auto-registration"
            )

    logger.info(f"Registered {len(tools)} Claude tool(s): {[t['name'] for t in tools]}")
    return tools
