"""
script_runner.py — Safely invokes execution scripts as subprocesses and
returns their JSON output.

Scripts are called as:
    python execution/<script>.py --arg1 val1 --arg2 val2 ...

The script must print a single JSON object to stdout.
"""

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

EXECUTION_DIR = Path(__file__).parent / "execution"
SCRIPT_TIMEOUT_SECONDS = 30


async def run_script(tool_name: str, tool_input: dict[str, Any]) -> dict[str, Any]:
    """
    Run the execution script for `tool_name` with the given `tool_input` dict.

    Args:
        tool_name:  Name matching the script file, e.g. "get_weather"
        tool_input: Dict of arguments Claude chose, e.g. {"city": "Bangalore"}

    Returns:
        Parsed JSON dict from the script's stdout, or {"error": "..."} on failure.
    """
    script_path = EXECUTION_DIR / f"{tool_name}.py"
    if not script_path.exists():
        logger.error(f"Script not found: {script_path}")
        return {"error": f"Execution script '{tool_name}' not found."}

    # Build argv list: --key value for each kwarg
    args = [sys.executable, str(script_path)]
    for key, value in tool_input.items():
        args.append(f"--{key}")
        # JSON-encode non-string values so the script can re-parse them
        if isinstance(value, (dict, list)):
            args.append(json.dumps(value))
        else:
            args.append(str(value))

    logger.info(f"Running script: {' '.join(args)}")

    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(EXECUTION_DIR.parent),
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=SCRIPT_TIMEOUT_SECONDS
        )

        if stderr.strip():
            logger.debug(f"[{tool_name}] stderr: {stderr.decode().strip()}")

        stdout_text = stdout.decode().strip()
        if not stdout_text:
            logger.error(f"[{tool_name}] No output from script")
            return {"error": f"Script '{tool_name}' produced no output."}

        result = json.loads(stdout_text)
        logger.info(f"[{tool_name}] result: {result}")
        return result

    except asyncio.TimeoutError:
        logger.error(f"[{tool_name}] Script timed out after {SCRIPT_TIMEOUT_SECONDS}s")
        return {"error": f"Script '{tool_name}' timed out."}
    except json.JSONDecodeError as e:
        logger.error(f"[{tool_name}] Invalid JSON output: {stdout_text!r} — {e}")
        return {"error": f"Script '{tool_name}' returned invalid JSON."}
    except Exception as e:
        logger.exception(f"[{tool_name}] Unexpected error: {e}")
        return {"error": str(e)}
