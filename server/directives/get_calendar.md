# Get Calendar

## Goal
Fetch the user's Google Calendar events for a specific date.

## Inputs
| Input | Required | Description |
|-------|----------|-------------|
| date  | No       | ISO date string YYYY-MM-DD. Defaults to today. |

## Tools/Scripts
- `execution/get_calendar.py` — Reads events from the user's primary Google Calendar.
  - Requires: `GOOGLE_CREDENTIALS_PATH` in .env pointing to a valid OAuth2 credentials JSON.

## Workflow
1. If no date is specified, use today's date.
2. Call `get_calendar` tool with `{"date": "YYYY-MM-DD"}`.
3. Read events out naturally as a short summary.
4. If asked about "tomorrow" or "next Monday", resolve the date yourself before calling the tool.

## Edge Cases
- If the credentials file is missing or expired, tell the user to re-run the Google auth setup.
- If there are no events, say the calendar is clear for that day.
- If more than 5 events, summarise by count and mention only the first 3 by time.

## Voice Output Format
Keep it natural. Example: "You have three things today — a dentist at nine, a team call at noon, and dinner with friends at seven."
