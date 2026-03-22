"""
get_email_summary.py — Summarise Gmail inbox using the Gmail API.

Usage:
    python execution/get_email_summary.py --limit 5 --unread_only true

Output JSON:
    {
        "result": "4 unread emails: ...",
        "display": "📧 4 unread",
        "emails": [{"from": "...", "subject": "...", "date": "..."}]
    }
"""

import argparse
import base64
import json
import os
import sys
from datetime import datetime
from email import policy
from email.parser import BytesParser
from pathlib import Path

from dotenv import load_dotenv

# Claude tool definition — read by tool_registry.py
TOOL_DEF = {
    "name": "get_email_summary",
    "description": (
        "Fetch a summary of recent or unread emails from the user's Gmail inbox. "
        "Returns sender, subject, and date — not full body text."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "limit": {
                "type": "integer",
                "description": "Number of emails to return (1-20). Defaults to 5.",
                "minimum": 1,
                "maximum": 20,
            },
            "unread_only": {
                "type": "boolean",
                "description": "If true, return only unread emails. Defaults to true.",
            },
        },
        "required": [],
    },
}

load_dotenv()


def _get_gmail_service():
    credentials_path = os.environ.get("GOOGLE_CREDENTIALS_PATH", "server/credentials.json")
    token_path = Path(credentials_path).parent / "gmail_token.json"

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

    SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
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

    return build("gmail", "v1", credentials=creds)


def _parse_sender(raw_from: str) -> str:
    """Extract display name from 'Name <email@example.com>' format."""
    if "<" in raw_from:
        return raw_from.split("<")[0].strip().strip('"')
    return raw_from.split("@")[0].strip()


def main(limit: int = 5, unread_only: bool = True) -> dict:
    limit = max(1, min(20, int(limit)))
    # Handle string "true"/"false" from argparse
    if isinstance(unread_only, str):
        unread_only = unread_only.lower() not in ("false", "0", "no")

    try:
        service = _get_gmail_service()
    except FileNotFoundError as e:
        return {"error": str(e)}
    except ImportError as e:
        return {"error": str(e)}
    except Exception as e:
        return {"error": f"Gmail auth error: {e}"}

    query = "is:unread" if unread_only else ""

    try:
        results = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=limit)
            .execute()
        )
    except Exception as e:
        return {"error": f"Gmail API error: {e}"}

    messages = results.get("messages", [])
    if not messages:
        label = "unread " if unread_only else ""
        return {
            "result": f"No {label}emails.",
            "display": "📧 Inbox clear",
            "emails": [],
        }

    emails = []
    for msg_ref in messages[:limit]:
        try:
            msg = (
                service.users()
                .messages()
                .get(userId="me", id=msg_ref["id"], format="metadata",
                     metadataHeaders=["From", "Subject", "Date"])
                .execute()
            )
            headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
            emails.append({
                "from": _parse_sender(headers.get("From", "Unknown")),
                "subject": headers.get("Subject", "(no subject)"),
                "date": headers.get("Date", ""),
            })
        except Exception:
            continue

    count = len(emails)
    label = "unread " if unread_only else ""
    senders = ", ".join(e["from"] for e in emails[:3])
    result_str = (
        f"{count} {label}email{'s' if count != 1 else ''} from: {senders}"
        + (f" and {count - 3} more" if count > 3 else "")
    )

    return {
        "result": result_str,
        "display": f"📧 {count} {label.strip()}",
        "emails": emails,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Summarise Gmail inbox")
    parser.add_argument("--limit", type=int, default=5, help="Number of emails")
    parser.add_argument("--unread_only", default="true", help="Unread only (true/false)")
    args = parser.parse_args()

    output = main(args.limit, args.unread_only)
    print(json.dumps(output))
