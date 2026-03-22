"""
set_timer.py — Validate and confirm a countdown timer.

The actual countdown runs in the server process (session.py), not here.
This script only validates the duration and returns the confirmation JSON
so the LLM can speak the acknowledgement immediately.

Usage:
    python execution/set_timer.py --seconds 60

Output JSON:
    {"result": "Timer set for 1 minute", "display": "⏱️ 01:00", "seconds": 60}
"""

import argparse
import json

# Claude tool definition — read by tool_registry.py
TOOL_DEF = {
    "name": "set_timer",
    "description": (
        "Start a countdown timer. Confirms immediately and alerts via voice when done. "
        "Always convert the user's duration to seconds before calling."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "seconds": {
                "type": "integer",
                "description": (
                    "Duration in seconds (5–10800). "
                    "Examples: 30 seconds → 30, 2 minutes → 120, 1.5 hours → 5400."
                ),
                "minimum": 5,
                "maximum": 10800,
            }
        },
        "required": ["seconds"],
    },
}


def _format_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} second{'s' if seconds != 1 else ''}"
    minutes = seconds // 60
    secs = seconds % 60
    if secs == 0:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{minutes} minute{'s' if minutes != 1 else ''} and {secs} second{'s' if secs != 1 else ''}"


def _format_display(seconds: int) -> str:
    m = seconds // 60
    s = seconds % 60
    return f"⏱️ {m:02d}:{s:02d}"


def main(seconds: int) -> dict:
    seconds = int(seconds)
    if seconds < 5 or seconds > 10800:
        return {"error": "Timer must be between 5 seconds and 3 hours."}

    return {
        "result": f"Timer set for {_format_duration(seconds)}",
        "display": _format_display(seconds),
        "seconds": seconds,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Set a countdown timer")
    parser.add_argument("--seconds", type=int, required=True, help="Duration in seconds")
    args = parser.parse_args()
    print(json.dumps(main(args.seconds)))
