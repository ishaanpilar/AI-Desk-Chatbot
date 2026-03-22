"""
get_news.py — Fetch top headlines from NewsAPI.org.

Usage:
    python execution/get_news.py --category technology --limit 5

Output JSON:
    {
        "result": "Top tech: ...",
        "display": "📰 Tech News",
        "headlines": ["headline 1", "headline 2", ...]
    }
"""

import argparse
import json
import os
import sys

import requests
from dotenv import load_dotenv

# Claude tool definition — read by tool_registry.py
TOOL_DEF = {
    "name": "get_news",
    "description": (
        "Fetch the latest top news headlines, optionally filtered by category. "
        "Returns a list of headlines and a short summary."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "category": {
                "type": "string",
                "description": (
                    "News category. One of: general, business, technology, sports, "
                    "entertainment, health, science. Defaults to 'general'."
                ),
                "enum": ["general", "business", "technology", "sports", "entertainment", "health", "science"],
            },
            "limit": {
                "type": "integer",
                "description": "Number of headlines to return (1-10). Defaults to 5.",
                "minimum": 1,
                "maximum": 10,
            },
        },
        "required": [],
    },
}

load_dotenv()
BASE_URL = "https://newsapi.org/v2/top-headlines"

CATEGORY_ICONS = {
    "general": "📰",
    "business": "💼",
    "technology": "💻",
    "sports": "⚽",
    "entertainment": "🎬",
    "health": "🏥",
    "science": "🔬",
}


def main(category: str = "general", limit: int = 5) -> dict:
    api_key = os.environ.get("NEWS_API_KEY", "").strip()
    if not api_key:
        return {"error": "NEWS_API_KEY is not set in .env"}

    limit = max(1, min(10, int(limit)))
    category = category.lower() if category else "general"

    try:
        resp = requests.get(
            BASE_URL,
            params={
                "apiKey": api_key,
                "category": category,
                "language": "en",
                "pageSize": limit,
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.HTTPError as e:
        if resp.status_code == 401:
            return {"error": "Invalid NewsAPI key"}
        return {"error": f"News API error: {e}"}
    except requests.exceptions.RequestException as e:
        return {"error": f"Network error: {e}"}

    articles = data.get("articles", [])
    if not articles:
        return {
            "result": f"No {category} headlines available right now.",
            "display": f"{CATEGORY_ICONS.get(category, '📰')} No news",
            "headlines": [],
        }

    headlines = [
        a["title"].split(" - ")[0].strip()  # strip source suffix
        for a in articles
        if a.get("title") and a["title"] != "[Removed]"
    ]

    icon = CATEGORY_ICONS.get(category, "📰")
    result_str = f"Top {category} news: " + ". ".join(headlines[:limit])
    display_str = f"{icon} {category.capitalize()} News"

    return {
        "result": result_str,
        "display": display_str,
        "headlines": headlines[:limit],
        "category": category,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch top news headlines")
    parser.add_argument("--category", default="general", help="News category")
    parser.add_argument("--limit", type=int, default=5, help="Number of headlines")
    args = parser.parse_args()

    output = main(args.category, args.limit)
    print(json.dumps(output))
