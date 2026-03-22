# Send WhatsApp

## Goal
Send a WhatsApp message to a contact by name using the contacts.json phone book.

## Inputs
| Input   | Required | Description |
|---------|----------|-------------|
| contact | Yes      | Contact name as spoken (e.g. "Priya", "Mom"). Looked up in contacts.json. |
| message | Yes      | The message text to send. |

## Tools/Scripts
- `execution/send_whatsapp.py` — Sends a WhatsApp message via Twilio or Green API.
  - Requires: `WHATSAPP_API_KEY`, `WHATSAPP_PHONE_ID` in .env
  - Requires: `server/contacts.json` with name → phone number mappings

## Workflow
1. Extract contact name and message text from the user's request.
2. **Always confirm before sending.** Say: "I'll send [message] to [contact]. Shall I go ahead?"
3. Wait for the user to say yes or confirm. If they say no or cancel, abort and say "OK, message not sent."
4. Once confirmed, call `send_whatsapp` tool with `{"contact": "<name>", "message": "<text>"}`.
5. Report the result.

## Edge Cases
- If the contact name is not found in contacts.json, say "I don't have a number for [name]. Want me to add one?"
- If the API returns an error, say the message could not be sent and to check the WhatsApp API credentials.
- Never send without explicit user confirmation.

## Voice Output Format
Confirmation ask: "Ready to send [message] to [contact] — just say yes to confirm."
Success: "Done — message sent to [contact]."
Failure: "Sorry, I couldn't send that message. There might be an issue with the WhatsApp connection."
