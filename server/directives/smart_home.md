# Smart Home Control

## Goal
Control smart home devices via Home Assistant — turn them on/off or toggle them.

## Inputs
| Input  | Required | Description |
|--------|----------|-------------|
| device | Yes      | Device name as spoken (e.g. "bedroom light", "fan"). Resolved via device_map.json. |
| action | Yes      | One of: `on`, `off`, `toggle`. |

## Tools/Scripts
- `execution/smart_home.py` — Calls the Home Assistant REST API.
  - Requires: `HOME_ASSISTANT_URL`, `HOME_ASSISTANT_TOKEN` in .env
  - Requires: `server/device_map.json` with friendly name → entity_id mappings

## Workflow
1. Map the spoken device name to an entity_id using device_map.json.
2. For irreversible changes (turning something off that might matter), confirm if the action is ambiguous.
3. Call `smart_home` tool with `{"device": "<spoken name>", "action": "<on|off|toggle>"}`.
4. Report the result.

## Edge Cases
- If device name is not in device_map.json, say "I don't recognise [name] as a device. You can add it to my device map."
- If Home Assistant is unreachable, say the smart home hub is offline.
- If action is unclear (user said "set the fan"), ask "On or off?"

## Voice Output Format
Short and done. Example: "Bedroom light is on." or "Fan turned off." or "I couldn't reach the smart home hub."
