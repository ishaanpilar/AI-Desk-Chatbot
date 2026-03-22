"""
append_to_sheet.py — Append rows to a Google Sheet.

Usage:
    python execution/append_to_sheet.py --sheet_id "1BxiM..." --rows_json '[["Alice", "30"]]'

Output JSON:
    {"result": "1 row appended", "display": "📊 Saved", "rows_added": 1}
"""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Claude tool definition — read by tool_registry.py
TOOL_DEF = {
    "name": "append_to_sheet",
    "description": (
        "Append one or more rows to a Google Sheet. "
        "Use this for logging data, tracking entries, or saving information to a spreadsheet."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "sheet_id": {
                "type": "string",
                "description": "The Google Sheets spreadsheet ID (from the URL)",
            },
            "rows_json": {
                "type": "string",
                "description": (
                    "JSON array of rows to append. Each row is an array of cell values. "
                    "Example: [[\"Alice\", \"30\", \"Engineer\"]]"
                ),
            },
        },
        "required": ["sheet_id", "rows_json"],
    },
}

load_dotenv()


def _get_sheets_service():
    credentials_path = os.environ.get("GOOGLE_CREDENTIALS_PATH", "server/credentials.json")
    token_path = Path(credentials_path).parent / "sheets_token.json"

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

    SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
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

    return build("sheets", "v4", credentials=creds)


def main(sheet_id: str, rows_json: str) -> dict:
    if not sheet_id.strip():
        return {"error": "sheet_id is required"}

    try:
        rows = json.loads(rows_json)
        if not isinstance(rows, list) or not rows:
            raise ValueError("rows_json must be a non-empty JSON array")
    except (json.JSONDecodeError, ValueError) as e:
        return {"error": f"Invalid rows_json: {e}"}

    try:
        service = _get_sheets_service()
    except FileNotFoundError as e:
        return {"error": str(e)}
    except ImportError as e:
        return {"error": str(e)}
    except Exception as e:
        return {"error": f"Google Sheets auth error: {e}"}

    body = {"values": rows}
    try:
        result = (
            service.spreadsheets()
            .values()
            .append(
                spreadsheetId=sheet_id,
                range="A1",
                valueInputOption="USER_ENTERED",
                insertDataOption="INSERT_ROWS",
                body=body,
            )
            .execute()
        )
    except Exception as e:
        return {"error": f"Google Sheets API error: {e}"}

    updates = result.get("updates", {})
    rows_added = updates.get("updatedRows", len(rows))

    return {
        "result": f"{rows_added} row{'s' if rows_added != 1 else ''} appended to sheet",
        "display": "📊 Saved",
        "rows_added": rows_added,
        "sheet_id": sheet_id,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Append rows to a Google Sheet")
    parser.add_argument("--sheet_id", required=True, help="Google Sheet ID")
    parser.add_argument("--rows_json", required=True, help='JSON array of rows, e.g. [["a","b"]]')
    args = parser.parse_args()

    output = main(args.sheet_id, args.rows_json)
    print(json.dumps(output))
