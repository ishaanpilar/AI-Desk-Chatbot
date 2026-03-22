# Set Timer

## Goal
Start a countdown timer for a specified duration. When time is up, Serina speaks "Time's up!" through the speaker.

## Inputs
| Input   | Required | Description |
|---------|----------|-------------|
| seconds | Yes      | Duration in seconds. Always convert to seconds before calling. |

## Tools/Scripts
- `execution/set_timer.py` — Validates duration and returns confirmation. The timer runs server-side and fires a voice alert when done.

## Workflow
1. Extract the duration from the user's request and convert to seconds.
2. Conversion examples:
   - "10 seconds" → 10
   - "90 seconds" → 90
   - "2 minutes" → 120
   - "half an hour" → 1800
   - "an hour" → 3600
   - "two and a half minutes" → 150
3. Call `set_timer` tool with `{"seconds": <n>}`.
4. Confirm the timer and speak the duration naturally.

## Edge Cases
- Minimum 5 seconds, maximum 3 hours (10800 seconds). If out of range, say why and ask for a valid duration.
- If a timer is already active, the existing timer will be replaced — mention this.

## Voice Output Format
Example: "Timer set for 10 seconds, I'll let you know when it's done."
On completion: Serina says "Time's up!" automatically.
