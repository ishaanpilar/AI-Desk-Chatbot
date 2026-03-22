"""
send_whatsapp.py — Send a WhatsApp message to a named contact.

Looks up the contact in server/contacts.json, then uses the WhatsApp
Cloud API (Meta / phone_number_id approach) or Green API depending on
which env vars are set.

Usage:
    python execution/send_whatsapp.py --contact "Priya" --message "I'll be late"

Output JSON:
    {"result": "Sent to Priya", "display": "✅ Sent"} on success
    {"error": "Contact not found: Priya"} on failure
"""

import argparse
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

# Claude tool definition — read by tool_registry.py
TOOL_DEF = {
    "name": "send_whatsapp",
    "description": (
        "Send a WhatsApp message to a named contact. "
        "The contact name is looked up in the contacts book. "
        "IMPORTANT: Claude must confirm with the user before calling this tool."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "contact": {
                "type": "string",
                "description": "Contact name (e.g. 'Priya', 'Mom')",
            },
            "message": {
                "type": "string",
                "description": "The message text to send",
            },
        },
        "required": ["contact", "message"],
    },
}

load_dotenv()

CONTACTS_PATH = Path(__file__).parent.parent / "contacts.json"


def _load_contacts() -> dict[str, str]:
    if not CONTACTS_PATH.exists():
        return {}
    with open(CONTACTS_PATH, encoding="utf-8") as f:
        return json.load(f)


def _find_contact(name: str, contacts: dict[str, str]) -> str | None:
    """Case-insensitive partial name match. Returns phone number or None."""
    name_lower = name.lower().strip()
    for key, phone in contacts.items():
        if key.lower() == name_lower or name_lower in key.lower():
            return phone
    return None


def _send_via_meta(phone: str, message: str) -> dict:
    """Send via Meta WhatsApp Cloud API."""
    phone_number_id = os.environ.get("WHATSAPP_PHONE_ID", "").strip()
    api_key = os.environ.get("WHATSAPP_API_KEY", "").strip()

    if not phone_number_id or not api_key:
        return {"error": "WHATSAPP_PHONE_ID and WHATSAPP_API_KEY must be set in .env"}

    url = f"https://graph.facebook.com/v19.0/{phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": phone.replace("+", "").replace("-", "").replace(" ", ""),
        "type": "text",
        "text": {"body": message},
    }

    resp = requests.post(url, json=payload, headers=headers, timeout=15)
    if resp.status_code not in (200, 201):
        return {"error": f"WhatsApp API returned {resp.status_code}: {resp.text[:200]}"}
    return None  # success


def main(contact: str, message: str) -> dict:
    contacts = _load_contacts()
    phone = _find_contact(contact, contacts)

    if not phone:
        return {"error": f"Contact not found: {contact}"}

    error = _send_via_meta(phone, message)
    if error:
        return error

    display_name = contact.strip().title()
    return {
        "result": f"Sent to {display_name}",
        "display": "✅ Sent",
        "contact": display_name,
        "phone": phone,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Send a WhatsApp message")
    parser.add_argument("--contact", required=True, help="Contact name")
    parser.add_argument("--message", required=True, help="Message text")
    args = parser.parse_args()

    output = main(args.contact, args.message)
    print(json.dumps(output))
