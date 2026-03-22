# Get Email Summary

## Goal
Summarise recent or unread emails from the user's Gmail inbox.

## Inputs
| Input       | Required | Description |
|-------------|----------|-------------|
| limit       | No       | Number of emails to summarise. Default 5. |
| unread_only | No       | If true, show only unread emails. Default true. |

## Tools/Scripts
- `execution/get_email_summary.py` — Reads emails from Gmail via the Gmail API.
  - Requires: `GOOGLE_CREDENTIALS_PATH` in .env pointing to valid OAuth2 credentials JSON.

## Workflow
1. Call `get_email_summary` with `{"limit": <n>, "unread_only": <true|false>}`.
2. Summarise the emails in plain speech — sender name and subject only, no body content unless asked.
3. If there are none, say the inbox is clear.

## Edge Cases
- If credentials are missing or expired, tell the user to re-authorise the Google integration.
- Do not read email body content aloud unless the user explicitly asks for the content of a specific email.
- If there are more than the requested limit, mention the total count.

## Voice Output Format
Example: "You have four unread emails. One from Rahul about the project deadline, one from Amazon with an order update, and two newsletters."
