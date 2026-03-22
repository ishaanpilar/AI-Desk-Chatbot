# Get News

## Goal
Fetch the latest news headlines for a given category.

## Inputs
| Input    | Required | Description |
|----------|----------|-------------|
| category | No       | One of: general, business, technology, sports, entertainment, health, science. Defaults to `general`. |
| limit    | No       | Number of headlines to return. Default 5, max 10. |

## Tools/Scripts
- `execution/get_news.py` — Calls NewsAPI.org top-headlines endpoint.
  - Requires: `NEWS_API_KEY` in .env

## Workflow
1. If the user says "news" without a category, use `general`.
2. Call `get_news` tool with `{"category": "<category>", "limit": <n>}`.
3. Read out the top headlines naturally as a short summary — do not list them one by one unless asked.
4. Offer to elaborate on any story if the user is interested.

## Edge Cases
- If NewsAPI returns no results for a category, say the news feed is empty and try `general`.
- On API error, tell the user the news service is unavailable and check the `NEWS_API_KEY`.

## Voice Output Format
Summarise the top stories as a flowing sentence or two. Example: "The top tech stories today are Apple's new chip announcement and a major data breach at a US bank."
