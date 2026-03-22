# Morning Briefing

## Goal
Deliver a combined start-of-day summary: weather, top news headlines, and today's calendar events — in that order.

## Inputs
| Input    | Required | Description |
|----------|----------|-------------|
| city     | No       | City for weather. Falls back to `home_city` in memory. |
| date     | No       | Date for calendar. Defaults to today. |
| category | No       | News category. Defaults to `general`. |

## Tools/Scripts
- `execution/get_weather.py` — current weather
- `execution/get_news.py` — top headlines
- `execution/get_calendar.py` — today's events
  - All three require their respective API keys in .env

## Workflow
1. Run `get_weather` → `get_news` → `get_calendar` in sequence (or parallel if supported).
2. Assemble results into a flowing spoken summary.
3. If any one service fails, skip it and mention that it was unavailable.
4. Keep the full briefing under 6 sentences.

## Edge Cases
- If calendar returns no events, say "and your calendar is clear today."
- If news returns nothing, skip the news section silently or say "no major news this morning."
- If all three fail, apologise and suggest checking internet and API keys.

## Voice Output Format
Deliver like a morning radio presenter — connected, warm, not robotic. Example: "Good morning! It's fourteen degrees and overcast in Bangalore. In the news, tech stocks are up and there's a new climate deal in Europe. And for your day — you have a team standup at ten and a dentist at three."
