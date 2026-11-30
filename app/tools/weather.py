"""Live Weather Forecast Tool for PulseGTA using Open-Meteo APIs.

Uses Open-Meteo's free Geocoding API and Forecast API (no API key required).
- Geocodes location (venue, address, or municipality) to coordinates in Ontario/Canada.
- Fetches daily forecast for date in America/Toronto timezone: min/max temp, precipitation probability, and WMO weather description.
- Enforces the ~16-day forecast horizon: returns "forecast not available yet" for dates beyond 16 days.
- Never guesses or invents weather data.
"""

from __future__ import annotations

import re
import urllib.parse
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

# WMO Weather Code to (Description, Precipitation Type) mapping
WMO_WEATHER_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear sky", "precipitation"),
    1: ("Mainly clear", "precipitation"),
    2: ("Partly cloudy", "precipitation"),
    3: ("Overcast", "precipitation"),
    45: ("Fog", "fog"),
    48: ("Depositing rime fog", "fog"),
    51: ("Light drizzle", "drizzle"),
    53: ("Moderate drizzle", "drizzle"),
    55: ("Dense drizzle", "drizzle"),
    56: ("Light freezing drizzle", "freezing drizzle"),
    57: ("Dense freezing drizzle", "freezing drizzle"),
    61: ("Slight rain", "rain"),
    63: ("Moderate rain", "rain"),
    65: ("Heavy rain", "rain"),
    66: ("Light freezing rain", "freezing rain"),
    67: ("Heavy freezing rain", "freezing rain"),
    71: ("Slight snow fall", "snow"),
    73: ("Moderate snow fall", "snow"),
    75: ("Heavy snow fall", "snow"),
    77: ("Snow grains", "snow"),
    80: ("Slight rain showers", "rain showers"),
    81: ("Moderate rain showers", "rain showers"),
    82: ("Violent rain showers", "rain showers"),
    85: ("Slight snow showers", "snow showers"),
    86: ("Heavy snow showers", "snow showers"),
    95: ("Thunderstorm", "thunderstorms"),
    96: ("Thunderstorm with slight hail", "thunderstorms and hail"),
    99: ("Thunderstorm with heavy hail", "thunderstorms and hail"),
}

GTA_MUNICIPALITIES: list[str] = [
    "Toronto", "Mississauga", "Brampton", "Markham", "Vaughan", "Richmond Hill",
    "Oakville", "Burlington", "Milton", "Halton Hills", "Ajax", "Pickering",
    "Whitby", "Oshawa", "Clarington", "Newmarket", "Aurora", "King",
    "Whitchurch-Stouffville", "East Gwillimbury", "Georgina", "Caledon",
    "Hamilton", "Kitchener", "Waterloo", "Cambridge", "Guelph", "London", "Ottawa", "Niagara Falls",
]


def geocode_location(location: str) -> tuple[float, float, str, str] | None:
    """Turn venue name, address, or city into coordinates using Open-Meteo Geocoding API."""
    clean_loc = location.strip()
    candidates: list[str] = [clean_loc]

    # Split by comma to check components (e.g. '100 Queen St W, Toronto, ON' -> 'Toronto')
    parts = [p.strip() for p in clean_loc.split(",") if p.strip()]
    if len(parts) > 1:
        candidates.extend(parts)
        for p in parts:
            candidates.append(f"{p}, Ontario")
            candidates.append(f"{p}, Canada")

    # Match known Ontario/GTA municipalities
    for m in GTA_MUNICIPALITIES:
        if re.search(rf"\b{re.escape(m)}\b", clean_loc, re.I):
            candidates.append(m)

    # GTA default
    candidates.append("Toronto")

    seen: set[str] = set()
    for cand in candidates:
        cand_key = cand.lower().strip()
        if cand_key in seen:
            continue
        seen.add(cand_key)

        url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(cand)}&count=5&language=en&format=json"
        try:
            r = httpx.get(url, timeout=5.0)
            if r.status_code != 200:
                continue
            data = r.json()
            results = data.get("results", [])
            # Prioritize Ontario or Canada entries
            for res in results:
                admin1 = res.get("admin1", "")
                country = res.get("country", "")
                if admin1 == "Ontario" or country == "Canada":
                    return float(res["latitude"]), float(res["longitude"]), res.get("name", cand), admin1 or country
            if results:
                return float(results[0]["latitude"]), float(results[0]["longitude"]), results[0].get("name", cand), results[0].get("admin1", "")
        except Exception:
            continue

    return None


def get_weather_forecast(location: str, date: str) -> dict[str, Any]:
    """Fetch live weather forecast for a venue, address, or city on a specific date using Open-Meteo.

    Call this tool ONLY for outdoor events or when the user explicitly asks about weather.
    Open-Meteo provides forecasts up to ~16 days ahead. For dates further out,
    returns 'forecast not available yet' (never guesses).

    Args:
        location: Venue name, address, or city (e.g. 'Nathan Phillips Square, Toronto', 'Mississauga').
        date: The event date in 'YYYY-MM-DD' format (or with time e.g. '2026-11-28 18:00').

    Returns:
        A dictionary containing min/max temperature, precipitation probability,
        weather description, source ('Open-Meteo'), and fetched date.
    """
    tz = ZoneInfo("America/Toronto")
    today = datetime.now(tz).date()

    # Extract YYYY-MM-DD
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", date)
    date_str = m.group(1) if m else date.strip()[:10]

    try:
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return {
            "status": "unavailable",
            "forecast": "forecast not available yet",
            "forecast_line": "Forecast (Open-Meteo): forecast not available yet",
            "message": "forecast not available yet",
            "location": location,
            "date": date,
            "source": "Open-Meteo",
            "fetched_date": str(today),
        }

    days_ahead = (target_date - today).days
    # Open-Meteo only forecasts up to ~16 days ahead
    if days_ahead < 0 or days_ahead > 16:
        return {
            "status": "unavailable",
            "forecast": "forecast not available yet",
            "forecast_line": "Forecast (Open-Meteo): forecast not available yet",
            "message": "forecast not available yet",
            "location": location,
            "date": date_str,
            "source": "Open-Meteo",
            "fetched_date": str(today),
        }

    coords = geocode_location(location)
    if not coords:
        return {
            "status": "unavailable",
            "forecast": "forecast not available yet",
            "forecast_line": "Forecast (Open-Meteo): forecast not available yet",
            "message": "forecast not available yet",
            "location": location,
            "date": date_str,
            "source": "Open-Meteo",
            "fetched_date": str(today),
        }

    lat, lon, place_name, region = coords
    forecast_url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={lat}&longitude={lon}&"
        f"daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&"
        f"timezone=America%2FToronto&start_date={date_str}&end_date={date_str}"
    )

    try:
        r = httpx.get(forecast_url, timeout=8.0)
        if r.status_code != 200:
            return {
                "status": "unavailable",
                "forecast": "forecast not available yet",
                "forecast_line": "Forecast (Open-Meteo): forecast not available yet",
                "message": "forecast not available yet",
                "location": location,
                "date": date_str,
                "source": "Open-Meteo",
                "fetched_date": str(today),
            }

        data = r.json()
        daily = data.get("daily", {})
        if not daily or not daily.get("time") or len(daily["time"]) == 0:
            return {
                "status": "unavailable",
                "forecast": "forecast not available yet",
                "forecast_line": "Forecast (Open-Meteo): forecast not available yet",
                "message": "forecast not available yet",
                "location": location,
                "date": date_str,
                "source": "Open-Meteo",
                "fetched_date": str(today),
            }

        min_temp = round(daily["temperature_2m_min"][0])
        max_temp = round(daily["temperature_2m_max"][0])
        precip_prob = daily["precipitation_probability_max"][0]
        if precip_prob is None:
            precip_prob = 0
        wmo_code = daily["weather_code"][0]

        desc, precip_type = WMO_WEATHER_CODES.get(wmo_code, ("Variable conditions", "precipitation"))

        if precip_prob > 0:
            forecast_summary = f"{min_temp}°C to {max_temp}°C, {precip_prob}% chance of {precip_type}"
        else:
            forecast_summary = f"{min_temp}°C to {max_temp}°C, {desc}"

        forecast_line = f"Forecast (Open-Meteo): {forecast_summary}"

        return {
            "status": "available",
            "forecast": forecast_summary,
            "forecast_line": forecast_line,
            "min_temperature": f"{min_temp}°C",
            "max_temperature": f"{max_temp}°C",
            "precipitation_probability": f"{precip_prob}%",
            "weather_description": desc,
            "location": f"{place_name}, {region}",
            "date": date_str,
            "source": "Open-Meteo",
            "fetched_date": str(today),
        }

    except Exception:
        return {
            "status": "unavailable",
            "forecast": "forecast not available yet",
            "forecast_line": "Forecast (Open-Meteo): forecast not available yet",
            "message": "forecast not available yet",
            "location": location,
            "date": date_str,
            "source": "Open-Meteo",
            "fetched_date": str(today),
        }
