"""
get_weather.py — Fetch current weather from OpenWeatherMap.

Usage:
    python execution/get_weather.py --city "Bangalore"

Output JSON:
    {"result": "23°C, Partly Cloudy", "display": "23°C ⛅", "city": "Bangalore"}
"""

import argparse
import json
import os
import sys

import requests
from dotenv import load_dotenv

# Claude tool definition — read by tool_registry.py
TOOL_DEF = {
    "name": "get_weather",
    "description": (
        "Get the current weather conditions and temperature for a city. "
        "Returns temperature in Celsius and a short weather description."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "city": {
                "type": "string",
                "description": "City name to get weather for, e.g. 'Bangalore'",
            }
        },
        "required": ["city"],
    },
}

load_dotenv()
BASE_URL = "https://api.openweathermap.org/data/2.5/weather"

WEATHER_ICONS = {
    "clear": "☀️",
    "cloud": "⛅",
    "rain": "🌧️",
    "drizzle": "🌦️",
    "thunder": "⛈️",
    "snow": "❄️",
    "mist": "🌫️",
    "fog": "🌫️",
    "haze": "🌫️",
}


def _weather_icon(description: str) -> str:
    desc_lower = description.lower()
    for keyword, icon in WEATHER_ICONS.items():
        if keyword in desc_lower:
            return icon
    return "🌡️"


def main(city: str) -> dict:
    api_key = os.environ.get("OPENWEATHER_API_KEY", "").strip()
    if not api_key:
        return {"error": "OPENWEATHER_API_KEY is not set in .env"}

    try:
        resp = requests.get(
            BASE_URL,
            params={"q": city, "appid": api_key, "units": "metric"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.HTTPError as e:
        if resp.status_code == 404:
            return {"error": f"City '{city}' not found"}
        if resp.status_code == 401:
            return {"error": "Invalid OpenWeatherMap API key"}
        return {"error": f"Weather API error: {e}"}
    except requests.exceptions.RequestException as e:
        return {"error": f"Network error: {e}"}

    temp = round(data["main"]["temp"])
    description = data["weather"][0]["description"].capitalize()
    icon = _weather_icon(description)
    city_name = data.get("name", city)
    country = data.get("sys", {}).get("country", "")

    result_str = f"{temp}°C, {description}"
    display_str = f"{temp}°C {icon}"
    location = f"{city_name}, {country}" if country else city_name

    return {
        "result": result_str,
        "display": display_str,
        "city": location,
        "temp_c": temp,
        "description": description,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Get current weather for a city")
    parser.add_argument("--city", required=True, help="City name")
    args = parser.parse_args()

    output = main(args.city)
    print(json.dumps(output))
