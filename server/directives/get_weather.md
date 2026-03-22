# Get Weather

## Goal
Fetch the current weather conditions and temperature for a given city.

## Inputs
| Input | Required | Description |
|-------|----------|-------------|
| city  | Yes      | City name to look up. Check memory for `home_city` before asking the user. |

## Tools/Scripts
- `execution/get_weather.py` — Calls OpenWeatherMap current weather API.
  - Requires: `OPENWEATHER_API_KEY` in .env

## Workflow
1. Check memory for stored `home_city`; use it if the user did not specify a city.
2. If no city is known, ask the user which city they want.
3. Call `get_weather` tool with `{"city": "<city name>"}`.
4. Speak the result naturally.
5. If the user mentioned a new city, offer to remember it as their home city.

## Edge Cases
- If the API returns an error, tell the user the weather service is unavailable and to check their OpenWeather API key.
- If the city name is ambiguous (e.g. "Springfield"), use the result as returned and mention the country if included.

## Voice Output Format
Speak temperature in degrees using the full word. Example: "It's currently twenty-three degrees and partly cloudy in Bangalore."
