# -*- coding: utf-8 -*-
"""
Weather & Solar MCP Server.

Exposes live weather and solar forecast tools via Model Context Protocol.
Data source: Open-Meteo API (free, no API key required).

Supports multiple Indian cities with automatic geocoding.

Transport: stdio (for local agent integration)

Tools exposed:
- get_weather_forecast: Live hourly weather forecast for any Indian city
- get_solar_forecast: Solar generation estimate based on irradiance data
- geocode_city: Resolve city name to coordinates
"""

import json
import math
from datetime import datetime, timedelta

import requests
from mcp.server.fastmcp import FastMCP

# Initialize MCP server
mcp = FastMCP("weather-solar-server")

# Pre-configured Indian facility locations
INDIAN_CITIES = {
    "chennai": {"lat": 13.08, "lon": 80.27, "state": "tamil_nadu"},
    "mumbai": {"lat": 19.07, "lon": 72.88, "state": "maharashtra"},
    "delhi": {"lat": 28.61, "lon": 77.21, "state": "delhi"},
    "bangalore": {"lat": 12.97, "lon": 77.59, "state": "karnataka"},
    "bengaluru": {"lat": 12.97, "lon": 77.59, "state": "karnataka"},
    "hyderabad": {"lat": 17.38, "lon": 78.49, "state": "telangana"},
    "pune": {"lat": 18.52, "lon": 73.86, "state": "maharashtra"},
    "ahmedabad": {"lat": 23.02, "lon": 72.57, "state": "gujarat"},
    "kolkata": {"lat": 22.57, "lon": 88.36, "state": "west_bengal"},
    "jaipur": {"lat": 26.91, "lon": 75.79, "state": "rajasthan"},
    "lucknow": {"lat": 26.85, "lon": 80.95, "state": "uttar_pradesh"},
    "coimbatore": {"lat": 11.01, "lon": 76.96, "state": "tamil_nadu"},
    "nagpur": {"lat": 21.15, "lon": 79.09, "state": "maharashtra"},
    "vizag": {"lat": 17.69, "lon": 83.22, "state": "andhra_pradesh"},
    "visakhapatnam": {"lat": 17.69, "lon": 83.22, "state": "andhra_pradesh"},
}

# Solar panel system defaults
SOLAR_SYSTEM_KWP = 500  # 500 kW peak rooftop system
PANEL_EFFICIENCY = 0.20
SYSTEM_LOSSES = 0.14  # inverter, wiring, soiling losses


@mcp.tool()
def geocode_city(city: str) -> dict:
    """Resolve an Indian city name to geographic coordinates.
    Returns latitude, longitude, and state. Supports major Indian industrial cities.

    Args:
        city: Name of the Indian city (e.g., "Chennai", "Mumbai", "Delhi")
    """
    city_lower = city.lower().strip()

    # Check pre-configured cities first
    if city_lower in INDIAN_CITIES:
        info = INDIAN_CITIES[city_lower]
        return {
            "city": city.title(),
            "latitude": info["lat"],
            "longitude": info["lon"],
            "state": info["state"],
            "source": "preconfigured",
        }

    # Fallback: Open-Meteo Geocoding API
    try:
        response = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "en", "format": "json"},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()

        if data.get("results"):
            result = data["results"][0]
            return {
                "city": result.get("name", city),
                "latitude": result["latitude"],
                "longitude": result["longitude"],
                "state": result.get("admin1", "unknown"),
                "country": result.get("country", "unknown"),
                "source": "geocoding_api",
            }
    except Exception as e:
        pass

    return {"error": f"Could not geocode city: {city}. Try one of: {', '.join(INDIAN_CITIES.keys())}"}


@mcp.tool()
def get_weather_forecast(city: str) -> dict:
    """Get live hourly weather forecast for tomorrow for an Indian city.
    Returns temperature, humidity, wind speed, cloud cover, and heatwave detection.
    Data comes from Open-Meteo API (real-time forecast data).

    Args:
        city: Name of the Indian city (e.g., "Chennai", "Mumbai", "Delhi")
    """
    # Resolve coordinates
    geo = geocode_city(city)
    if "error" in geo:
        return geo

    lat, lon = geo["latitude"], geo["longitude"]

    # Fetch from Open-Meteo
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": ",".join([
            "temperature_2m",
            "relative_humidity_2m",
            "wind_speed_10m",
            "cloud_cover",
            "direct_radiation",
            "diffuse_radiation",
            "global_tilted_irradiance",
        ]),
        "timezone": "Asia/Kolkata",
        "forecast_days": 3,
    }

    try:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params=params,
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        return {"error": f"Weather API request failed: {str(e)}"}

    hourly = data.get("hourly", {})
    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [])
    humidity = hourly.get("relative_humidity_2m", [])
    wind = hourly.get("wind_speed_10m", [])
    clouds = hourly.get("cloud_cover", [])

    # Extract tomorrow's data (hours 24-47)
    tomorrow_start = 24
    tomorrow_end = 48
    tomorrow_temps = temps[tomorrow_start:tomorrow_end]
    tomorrow_humidity = humidity[tomorrow_start:tomorrow_end]
    tomorrow_wind = wind[tomorrow_start:tomorrow_end]
    tomorrow_clouds = clouds[tomorrow_start:tomorrow_end]
    tomorrow_times = times[tomorrow_start:tomorrow_end]

    # Determine date
    if tomorrow_times:
        forecast_date = tomorrow_times[0].split("T")[0]
    else:
        forecast_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    # Heatwave detection (India IMD criteria: max >= 40°C or 4.5°C above normal)
    max_temp = max(tomorrow_temps) if tomorrow_temps else 0
    min_temp = min(tomorrow_temps) if tomorrow_temps else 0
    avg_temp = sum(tomorrow_temps) / len(tomorrow_temps) if tomorrow_temps else 0
    is_heatwave = max_temp >= 40.0

    return {
        "city": geo["city"],
        "state": geo.get("state", "unknown"),
        "date": forecast_date,
        "coordinates": {"latitude": lat, "longitude": lon},
        "hourly": {
            "time": tomorrow_times,
            "temperature_2m": tomorrow_temps,
            "relative_humidity_2m": tomorrow_humidity,
            "wind_speed_10m": tomorrow_wind,
            "cloud_cover": tomorrow_clouds,
        },
        "summary": {
            "max_temperature_c": round(max_temp, 1),
            "min_temperature_c": round(min_temp, 1),
            "avg_temperature_c": round(avg_temp, 1),
            "is_heatwave": is_heatwave,
            "avg_humidity_percent": round(sum(tomorrow_humidity) / len(tomorrow_humidity), 1) if tomorrow_humidity else 0,
            "avg_wind_kmh": round(sum(tomorrow_wind) / len(tomorrow_wind), 1) if tomorrow_wind else 0,
        },
        "source": "open-meteo.com (live)",
    }


@mcp.tool()
def get_solar_forecast(city: str, system_capacity_kwp: float = 500.0) -> dict:
    """Get solar energy generation forecast for tomorrow based on live irradiance data.
    Estimates hourly solar generation for a rooftop PV system.

    Args:
        city: Name of the Indian city (e.g., "Chennai", "Mumbai")
        system_capacity_kwp: Installed solar PV capacity in kWp (default: 500 kW)
    """
    # Resolve coordinates
    geo = geocode_city(city)
    if "error" in geo:
        return geo

    lat, lon = geo["latitude"], geo["longitude"]

    # Fetch solar radiation data
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "global_tilted_irradiance,direct_radiation,diffuse_radiation",
        "timezone": "Asia/Kolkata",
        "forecast_days": 3,
    }

    try:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params=params,
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        return {"error": f"Solar API request failed: {str(e)}"}

    hourly = data.get("hourly", {})
    times = hourly.get("time", [])
    gti = hourly.get("global_tilted_irradiance", [])

    # Extract tomorrow's data
    tomorrow_gti = gti[24:48]
    tomorrow_times = times[24:48]

    if not tomorrow_gti:
        return {"error": "No solar radiation data available for tomorrow"}

    # Calculate solar generation
    # Formula: Generation (kW) = GTI (W/m²) × System_kWp / 1000 × (1 - losses)
    hourly_generation_kw = []
    for irradiance in tomorrow_gti:
        if irradiance and irradiance > 0:
            gen = (irradiance / 1000.0) * system_capacity_kwp * (1 - SYSTEM_LOSSES)
            hourly_generation_kw.append(round(gen, 1))
        else:
            hourly_generation_kw.append(0.0)

    total_kwh = round(sum(hourly_generation_kw), 1)
    peak_kw = round(max(hourly_generation_kw), 1) if hourly_generation_kw else 0
    peak_hour = hourly_generation_kw.index(peak_kw) if peak_kw > 0 else 12

    # Determine date
    forecast_date = tomorrow_times[0].split("T")[0] if tomorrow_times else "tomorrow"

    return {
        "city": geo["city"],
        "date": forecast_date,
        "system_capacity_kwp": system_capacity_kwp,
        "hourly": {
            "time": tomorrow_times,
            "generation_kw": hourly_generation_kw,
            "irradiance_wm2": tomorrow_gti,
        },
        "summary": {
            "total_generation_kwh": total_kwh,
            "peak_generation_kw": peak_kw,
            "peak_hour": peak_hour,
            "capacity_factor_percent": round((total_kwh / (system_capacity_kwp * 24)) * 100, 1),
            "generation_hours": sum(1 for g in hourly_generation_kw if g > 0),
        },
        "source": "open-meteo.com (live)",
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
