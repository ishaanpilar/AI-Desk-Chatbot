"""
smart_home.py — Control smart home devices via Home Assistant REST API.

Looks up the friendly device name in server/device_map.json to get the
entity_id, then calls the appropriate Home Assistant service.

Usage:
    python execution/smart_home.py --device "bedroom light" --action on

Output JSON:
    {"result": "Bedroom light turned on", "display": "💡 On"}
    {"error": "Device not found: bedroom light"}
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
    "name": "smart_home",
    "description": (
        "Control a smart home device via Home Assistant. "
        "Turn a device on, off, or toggle it."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "device": {
                "type": "string",
                "description": "Friendly device name as spoken, e.g. 'bedroom light', 'fan'",
            },
            "action": {
                "type": "string",
                "description": "Action to perform: 'on', 'off', or 'toggle'",
                "enum": ["on", "off", "toggle"],
            },
        },
        "required": ["device", "action"],
    },
}

load_dotenv()

DEVICE_MAP_PATH = Path(__file__).parent.parent / "device_map.json"

# Map of entity_id domain → HA service domain
DOMAIN_SERVICES = {
    "light": "light",
    "switch": "switch",
    "fan": "fan",
    "cover": "cover",
    "media_player": "media_player",
    "climate": "climate",
    "automation": "automation",
    "input_boolean": "input_boolean",
}

ACTION_DISPLAY = {
    "on": ("turn_on", "✅ On"),
    "off": ("turn_off", "❌ Off"),
    "toggle": ("toggle", "🔄 Toggle"),
}


def _load_device_map() -> dict[str, str]:
    if not DEVICE_MAP_PATH.exists():
        return {}
    with open(DEVICE_MAP_PATH, encoding="utf-8") as f:
        return json.load(f)


def _find_entity(device_name: str, device_map: dict[str, str]) -> str | None:
    name_lower = device_name.lower().strip()
    for friendly, entity_id in device_map.items():
        if friendly.lower() == name_lower or name_lower in friendly.lower():
            return entity_id
    return None


def main(device: str, action: str) -> dict:
    ha_url = os.environ.get("HOME_ASSISTANT_URL", "").rstrip("/")
    ha_token = os.environ.get("HOME_ASSISTANT_TOKEN", "").strip()

    if not ha_url or not ha_token:
        return {"error": "HOME_ASSISTANT_URL and HOME_ASSISTANT_TOKEN must be set in .env"}

    action = action.lower().strip()
    if action not in ACTION_DISPLAY:
        return {"error": f"Invalid action '{action}'. Use: on, off, or toggle."}

    device_map = _load_device_map()
    entity_id = _find_entity(device, device_map)

    if not entity_id:
        return {"error": f"Device not found: {device}. Add it to device_map.json."}

    # Determine the service domain from the entity_id prefix
    domain = entity_id.split(".")[0]
    service_domain = DOMAIN_SERVICES.get(domain, domain)
    service_action, display_icon = ACTION_DISPLAY[action]

    url = f"{ha_url}/api/services/{service_domain}/{service_action}"
    headers = {
        "Authorization": f"Bearer {ha_token}",
        "Content-Type": "application/json",
    }

    try:
        resp = requests.post(
            url,
            json={"entity_id": entity_id},
            headers=headers,
            timeout=10,
        )
        resp.raise_for_status()
    except requests.exceptions.ConnectionError:
        return {"error": "Cannot reach Home Assistant. Is the hub online?"}
    except requests.exceptions.HTTPError as e:
        if resp.status_code == 401:
            return {"error": "Home Assistant token is invalid or expired."}
        return {"error": f"Home Assistant returned {resp.status_code}: {e}"}
    except requests.exceptions.RequestException as e:
        return {"error": f"Network error: {e}"}

    device_title = device.strip().title()
    action_past = {"on": "turned on", "off": "turned off", "toggle": "toggled"}[action]

    return {
        "result": f"{device_title} {action_past}",
        "display": display_icon,
        "entity_id": entity_id,
        "action": action,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Control a smart home device")
    parser.add_argument("--device", required=True, help="Device friendly name")
    parser.add_argument("--action", required=True, choices=["on", "off", "toggle"], help="Action")
    args = parser.parse_args()

    output = main(args.device, args.action)
    print(json.dumps(output))
