"""
============================================================
 WEATHER MCP SERVER — Real Data via Open-Meteo (no API key)
============================================================
 APIs used (both FREE, no sign-up needed):
   Geocoding : https://geocoding-api.open-meteo.com
   Weather   : https://api.open-meteo.com

 Flow for every request:
   city name  →  geocoding API (lat/lon)  →  weather API  →  result
============================================================
"""

import json
import asyncio
import httpx
from mcp.server import Server
from mcp.server.stdio import stdio_server
import mcp.types as types

app = Server("weather-server")

# ── WMO weather code → human readable ────────────────────────────────────────
# Full table: https://open-meteo.com/en/docs#weathervariables
WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Foggy", 48: "Icy fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Heavy drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
    80: "Slight showers", 81: "Moderate showers", 82: "Violent showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Heavy thunderstorm",
}

def describe_weather(code: int) -> str:
    return WMO_CODES.get(code, f"Unknown (code {code})")

def weather_emoji(code: int) -> str:
    if code == 0:             return "☀️"
    if code in (1, 2):        return "🌤"
    if code == 3:             return "☁️"
    if code in (45, 48):      return "🌫"
    if code in range(51, 68): return "🌧"
    if code in range(71, 78): return "❄️"
    if code in range(80, 83): return "🌦"
    if code in range(95, 100):return "⛈"
    return "🌡"


# ── Shared httpx client (reused across requests) ──────────────────────────────
http = httpx.AsyncClient(timeout=10)


async def geocode(city: str) -> dict:
    """Convert a city name to lat/lon using Open-Meteo's geocoding API."""
    resp = await http.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": city, "count": 1, "language": "en", "format": "json"},
    )
    resp.raise_for_status()
    results = resp.json().get("results")
    if not results:
        raise ValueError(f'City "{city}" not found. Try a more specific name.')
    r = results[0]
    return {
        "name":     r["name"],
        "country":  r.get("country", ""),
        "lat":      r["latitude"],
        "lon":      r["longitude"],
        "timezone": r.get("timezone", "auto"),
    }


async def fetch_current(lat: float, lon: float, timezone: str) -> dict:
    """Fetch current weather from Open-Meteo."""
    resp = await http.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude":  lat,
            "longitude": lon,
            "timezone":  timezone,
            "current": ",".join([
                "temperature_2m",
                "relative_humidity_2m",
                "apparent_temperature",
                "wind_speed_10m",
                "wind_direction_10m",
                "weather_code",
                "precipitation",
                "cloud_cover",
            ]),
        },
    )
    resp.raise_for_status()
    return resp.json()["current"]


async def fetch_forecast(lat: float, lon: float, timezone: str, days: int) -> dict:
    """Fetch daily forecast from Open-Meteo."""
    resp = await http.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude":     lat,
            "longitude":    lon,
            "timezone":     timezone,
            "forecast_days": days,
            "daily": ",".join([
                "weather_code",
                "temperature_2m_max",
                "temperature_2m_min",
                "precipitation_sum",
                "wind_speed_10m_max",
            ]),
        },
    )
    resp.raise_for_status()
    return resp.json()["daily"]


# ════════════════════════════════════════════════════════════════════════════
#  TOOLS
# ════════════════════════════════════════════════════════════════════════════

@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="get_current_weather",
            description="Get real-time current weather for any city in the world",
            inputSchema={
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "City name, e.g. 'Mumbai' or 'New York'"}
                },
                "required": ["city"]
            }
        ),
        types.Tool(
            name="get_forecast",
            description="Get a daily weather forecast (up to 7 days) for any city",
            inputSchema={
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "City name"},
                    "days": {"type": "integer", "description": "Forecast days (1–7)", "minimum": 1, "maximum": 7, "default": 5},
                },
                "required": ["city"]
            }
        ),
        types.Tool(
            name="compare_weather",
            description="Compare current weather between two cities",
            inputSchema={
                "type": "object",
                "properties": {
                    "city1": {"type": "string"},
                    "city2": {"type": "string"},
                },
                "required": ["city1", "city2"]
            }
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:

    # ── get_current_weather ───────────────────────────────────────────────────
    if name == "get_current_weather":
        city = arguments["city"]
        try:
            geo = await geocode(city)
            cur = await fetch_current(geo["lat"], geo["lon"], geo["timezone"])
        except ValueError as e:
            return [types.TextContent(type="text", text=f"❌ {e}")]
        except httpx.HTTPError as e:
            return [types.TextContent(type="text", text=f"❌ API error: {e}")]

        code    = cur["weather_code"]
        emoji   = weather_emoji(code)
        cond    = describe_weather(code)
        temp    = cur["temperature_2m"]
        feels   = cur["apparent_temperature"]
        humid   = cur["relative_humidity_2m"]
        wind    = cur["wind_speed_10m"]
        wind_dir= cur["wind_direction_10m"]
        precip  = cur["precipitation"]
        clouds  = cur["cloud_cover"]

        lines = [
            f"{emoji}  Current Weather — {geo['name']}, {geo['country']}",
            "─" * 40,
            f"🌡  Temperature   : {temp}°C  (feels like {feels}°C)",
            f"☁️  Condition     : {cond}",
            f"💧  Humidity      : {humid}%",
            f"🌧  Precipitation : {precip} mm",
            f"☁️  Cloud Cover   : {clouds}%",
            f"💨  Wind          : {wind} km/h  ({wind_dir}°)",
            "",
            f"📡  Data from Open-Meteo (open-meteo.com)",
        ]
        return [types.TextContent(type="text", text="\n".join(lines))]

    # ── get_forecast ──────────────────────────────────────────────────────────
    elif name == "get_forecast":
        city = arguments["city"]
        days = arguments.get("days", 5)
        try:
            geo  = await geocode(city)
            data = await fetch_forecast(geo["lat"], geo["lon"], geo["timezone"], days)
        except ValueError as e:
            return [types.TextContent(type="text", text=f"❌ {e}")]
        except httpx.HTTPError as e:
            return [types.TextContent(type="text", text=f"❌ API error: {e}")]

        lines = [
            f"📅  {days}-Day Forecast — {geo['name']}, {geo['country']}",
            "─" * 45,
        ]
        for i in range(days):
            date    = data["time"][i]
            code    = data["weather_code"][i]
            hi      = data["temperature_2m_max"][i]
            lo      = data["temperature_2m_min"][i]
            rain    = data["precipitation_sum"][i]
            wind    = data["wind_speed_10m_max"][i]
            emoji   = weather_emoji(code)
            cond    = describe_weather(code)
            lines.append(
                f"  {date}  {emoji} {cond:<20}  ↑{hi}°C ↓{lo}°C  🌧{rain}mm  💨{wind}km/h"
            )

        lines.append("")
        lines.append("📡  Data from Open-Meteo (open-meteo.com)")
        return [types.TextContent(type="text", text="\n".join(lines))]

    # ── compare_weather ───────────────────────────────────────────────────────
    elif name == "compare_weather":
        city1, city2 = arguments["city1"], arguments["city2"]
        try:
            geo1 = await geocode(city1)
            geo2 = await geocode(city2)
            cur1 = await fetch_current(geo1["lat"], geo1["lon"], geo1["timezone"])
            cur2 = await fetch_current(geo2["lat"], geo2["lon"], geo2["timezone"])
        except ValueError as e:
            return [types.TextContent(type="text", text=f"❌ {e}")]
        except httpx.HTTPError as e:
            return [types.TextContent(type="text", text=f"❌ API error: {e}")]

        def row(label, v1, v2, unit=""):
            return f"  {label:<16} {str(v1)+unit:<16} {v2}{unit}"

        warmer = geo1["name"] if cur1["temperature_2m"] >= cur2["temperature_2m"] else geo2["name"]
        wetter = geo1["name"] if cur1["precipitation"] >= cur2["precipitation"] else geo2["name"]

        lines = [
            "🌍  Weather Comparison",
            "─" * 50,
            f"  {'':16} {geo1['name']:<16} {geo2['name']}",
            "─" * 50,
            row("Temperature",   cur1["temperature_2m"],    cur2["temperature_2m"],    "°C"),
            row("Feels Like",    cur1["apparent_temperature"], cur2["apparent_temperature"], "°C"),
            row("Condition",     describe_weather(cur1["weather_code"]), describe_weather(cur2["weather_code"])),
            row("Humidity",      cur1["relative_humidity_2m"], cur2["relative_humidity_2m"], "%"),
            row("Precipitation", cur1["precipitation"],     cur2["precipitation"],     "mm"),
            row("Wind Speed",    cur1["wind_speed_10m"],    cur2["wind_speed_10m"],    "km/h"),
            "─" * 50,
            f"  🌡  {warmer} is warmer.",
            f"  🌧  {wetter} has more precipitation.",
            "",
            "📡  Data from Open-Meteo (open-meteo.com)",
        ]
        return [types.TextContent(type="text", text="\n".join(lines))]

    else:
        raise ValueError(f"Unknown tool: {name}")


# ════════════════════════════════════════════════════════════════════════════
#  RESOURCES  — URI: weather://<city>/current  and  weather://<city>/forecast
# ════════════════════════════════════════════════════════════════════════════

@app.list_resources()
async def list_resources() -> list[types.Resource]:
    # Resources are dynamic (any city), so we just advertise example URIs
    examples = ["delhi", "london", "new-york", "tokyo", "sydney"]
    resources = []
    for city in examples:
        resources.append(types.Resource(
            uri=f"weather://{city}/current",
            name=f"{city.title()} — current (JSON)",
            mimeType="application/json"
        ))
        resources.append(types.Resource(
            uri=f"weather://{city}/forecast",
            name=f"{city.title()} — 5-day forecast (JSON)",
            mimeType="application/json"
        ))
    return resources


@app.read_resource()
async def read_resource(uri: types.AnyUrl) -> str:
    uri_str = str(uri)
    if not uri_str.startswith("weather://"):
        raise ValueError(f"Unknown URI scheme: {uri_str}")

    parts   = uri_str.replace("weather://", "").split("/")
    city    = parts[0].replace("-", " ")
    kind    = parts[1]

    geo = await geocode(city)

    if kind == "current":
        cur = await fetch_current(geo["lat"], geo["lon"], geo["timezone"])
        return json.dumps({
            "city":    geo["name"],
            "country": geo["country"],
            "lat":     geo["lat"],
            "lon":     geo["lon"],
            "current": {
                "temperature_c":      cur["temperature_2m"],
                "feels_like_c":       cur["apparent_temperature"],
                "condition":          describe_weather(cur["weather_code"]),
                "humidity_pct":       cur["relative_humidity_2m"],
                "precipitation_mm":   cur["precipitation"],
                "wind_speed_kmh":     cur["wind_speed_10m"],
                "cloud_cover_pct":    cur["cloud_cover"],
            }
        }, indent=2)

    elif kind == "forecast":
        data = await fetch_forecast(geo["lat"], geo["lon"], geo["timezone"], 5)
        days = []
        for i in range(5):
            days.append({
                "date":          data["time"][i],
                "condition":     describe_weather(data["weather_code"][i]),
                "temp_max_c":    data["temperature_2m_max"][i],
                "temp_min_c":    data["temperature_2m_min"][i],
                "precipitation_mm": data["precipitation_sum"][i],
                "wind_max_kmh":  data["wind_speed_10m_max"][i],
            })
        return json.dumps({"city": geo["name"], "country": geo["country"], "forecast": days}, indent=2)

    else:
        raise ValueError(f"Unknown resource type: {kind}")


# ── Entry point ───────────────────────────────────────────────────────────────
async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())

if __name__ == "__main__":
    asyncio.run(main())
