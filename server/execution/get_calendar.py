"""
get_calendar.py — Fetch Google Calendar events for a given date.

Usage:
    python execution/get_calendar.py --date 2026-03-20

Output JSON:
    {
        "result": "3 events: ...",
        "display": "📅 3 events",
        "events": [{"time": "09:00", "title": "Dentist"}, ...]
    }
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from dotenv import load_dotenv

# Claude tool definition — read by tool_registry.py
TOOL_DEF = {
    "name": "get_calendar",
    "description": (
        "Fetch the user's Google Calendar events for a specific date. "
        "Returns event times and titles."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "date": {
                "type": "string",
                "description": (
                    "ISO date string YYYY-MM-DD. Defaults to today if omitted."
                ),
            }
        },
        "required": [],
    },
}

load_dotenv()


def _get_calendar_service():
    """Build and return a Google Calendar API service object."""
    credentials_path = os.environ.get("GOOGLE_CREDENTIALS_PATH", "server/credentials.json")
    token_path = Path(credentials_path).parent / "token.json"

    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError:
        raise ImportError(
            "Google API libraries not installed. Run: "
            "pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib"
        )

    SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
    creds = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not Path(credentials_path).exists():
                raise FileNotFoundError(
                    f"Google credentials not found at: {credentials_path}"
                )
            flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json())

    return build("calendar", "v3", credentials=creds)


def main(date: str | None = None) -> dict:
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")

    try:
        target_date = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return {"error": f"Invalid date format: '{date}'. Use YYYY-MM-DD."}

    # Build RFC3339 bounds for the target day (local midnight to midnight)
    day_start = datetime(target_date.year, target_date.month, target_date.day, 0, 0, 0)
    day_end = day_start + timedelta(days=1)
    time_min = day_start.astimezone(timezone.utc).isoformat()
    time_max = day_end.astimezone(timezone.utc).isoformat()

    try:
        service = _get_calendar_service()
        events_result = (
            service.events()
            .list(
                calendarId="primary",
                timeMin=time_min,
                timeMax=time_max,
                singleEvents=True,
                orderBy="startTime",
                maxResults=20,
            )
            .execute()
        )
    except FileNotFoundError as e:
        return {"error": str(e)}
    except Exception as e:
        return {"error": f"Google Calendar error: {e}"}

    raw_events = events_result.get("items", [])
    events = []
    for ev in raw_events:
        start = ev.get("start", {})
        start_dt = start.get("dateTime", start.get("date", ""))
        if "T" in start_dt:
            time_str = datetime.fromisoformat(start_dt).strftime("%H:%M")
        else:
            time_str = "All day"
        events.append({"time": time_str, "title": ev.get("summary", "Untitled")})

    if not events:
        return {
            "result": f"No events on {date}.",
            "display": "📅 Clear",
            "events": [],
            "date": date,
        }

    count = len(events)
    summary_parts = [f"{e['time']} {e['title']}" for e in events[:5]]
    result_str = f"{count} event{'s' if count != 1 else ''}: " + ", ".join(summary_parts)
    if count > 5:
        result_str += f" (and {count - 5} more)"

    return {
        "result": result_str,
        "display": f"📅 {count} event{'s' if count != 1 else ''}",
        "events": events,
        "date": date,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch Google Calendar events")
    parser.add_argument("--date", default=None, help="Date YYYY-MM-DD (default: today)")
    args = parser.parse_args()

    output = main(args.date)
    print(json.dumps(output))
