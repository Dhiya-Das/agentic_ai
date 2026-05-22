# -*- coding: utf-8 -*-
"""
Carbon Intensity MCP Server.

Provides grid carbon intensity estimates for Indian states.
Uses a model based on:
- Time of day (coal plants ramp up in evening)
- Solar availability (from live weather data)
- State-specific generation mix data from CEA (Central Electricity Authority)

Transport: stdio

Tools exposed:
- get_carbon_intensity: Hourly carbon intensity forecast for an Indian state
- get_state_energy_mix: Generation mix breakdown for a state
"""

import math
from datetime import datetime, timedelta

import requests
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("carbon-intensity-server")

# State-level generation mix data (approximate from CEA reports)
# Source: CEA Monthly Reports, simplified for demo
STATE_ENERGY_MIX = {
    "tamil_nadu": {
        "coal_percent": 35,
        "gas_percent": 5,
        "solar_percent": 25,
        "wind_percent": 25,
        "hydro_percent": 8,
        "nuclear_percent": 2,
        "avg_emission_factor_gco2_kwh": 650,
    },
    "maharashtra": {
        "coal_percent": 55,
        "gas_percent": 10,
        "solar_percent": 15,
        "wind_percent": 10,
        "hydro_percent": 8,
        "nuclear_percent": 2,
        "avg_emission_factor_gco2_kwh": 780,
    },
    "karnataka": {
        "coal_percent": 25,
        "gas_percent": 5,
        "solar_percent": 30,
        "wind_percent": 15,
        "hydro_percent": 23,
        "nuclear_percent": 2,
        "avg_emission_factor_gco2_kwh": 550,
    },
    "delhi": {
        "coal_percent": 60,
        "gas_percent": 20,
        "solar_percent": 10,
        "wind_percent": 2,
        "hydro_percent": 5,
        "nuclear_percent": 3,
        "avg_emission_factor_gco2_kwh": 850,
    },
    "gujarat": {
        "coal_percent": 45,
        "gas_percent": 15,
        "solar_percent": 20,
        "wind_percent": 12,
        "hydro_percent": 5,
        "nuclear_percent": 3,
        "avg_emission_factor_gco2_kwh": 720,
    },
    "rajasthan": {
        "coal_percent": 40,
        "gas_percent": 5,
        "solar_percent": 30,
        "wind_percent": 18,
        "hydro_percent": 5,
        "nuclear_percent": 2,
        "avg_emission_factor_gco2_kwh": 680,
    },
    "telangana": {
        "coal_percent": 50,
        "gas_percent": 10,
        "solar_percent": 20,
        "wind_percent": 8,
        "hydro_percent": 10,
        "nuclear_percent": 2,
        "avg_emission_factor_gco2_kwh": 740,
    },
    "west_bengal": {
        "coal_percent": 65,
        "gas_percent": 8,
        "solar_percent": 8,
        "wind_percent": 2,
        "hydro_percent": 5,
        "nuclear_percent": 2,
        "avg_emission_factor_gco2_kwh": 880,
    },
    "uttar_pradesh": {
        "coal_percent": 55,
        "gas_percent": 10,
        "solar_percent": 15,
        "wind_percent": 3,
        "hydro_percent": 5,
        "nuclear_percent": 2,
        "avg_emission_factor_gco2_kwh": 820,
    },
}

# Emission factors by source (gCO2/kWh)
EMISSION_FACTORS = {
    "coal": 950,
    "gas": 450,
    "solar": 0,
    "wind": 0,
    "hydro": 0,
    "nuclear": 0,
}


def _get_solar_availability(lat: float, lon: float) -> list[float]:
    """Fetch tomorrow's hourly solar irradiance as a proxy for renewable availability."""
    try:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "hourly": "global_tilted_irradiance",
                "timezone": "Asia/Kolkata",
                "forecast_days": 3,
            },
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        gti = data.get("hourly", {}).get("global_tilted_irradiance", [])
        # Tomorrow's data (hours 24-47)
        return gti[24:48] if len(gti) >= 48 else [0] * 24
    except Exception:
        # Fallback: typical solar curve for India
        return [0, 0, 0, 0, 0, 10, 100, 250, 450, 600, 700, 750,
                780, 750, 700, 600, 400, 200, 50, 0, 0, 0, 0, 0]


def _compute_hourly_carbon_intensity(state_mix: dict, solar_curve: list[float]) -> list[dict]:
    """
    Compute hourly carbon intensity based on:
    - Base generation mix (coal, gas)
    - Solar availability (displaces coal during sunny hours)
    - Evening ramp (coal peakers for evening demand)
    """
    base_coal = state_mix["coal_percent"] / 100.0
    base_gas = state_mix["gas_percent"] / 100.0
    solar_capacity = state_mix["solar_percent"] / 100.0
    wind_capacity = state_mix["wind_percent"] / 100.0

    # Normalize solar curve to 0-1
    max_irradiance = max(solar_curve) if max(solar_curve) > 0 else 1
    solar_normalized = [s / max_irradiance for s in solar_curve]

    hourly = []
    for hour in range(24):
        # Solar displaces coal proportionally to irradiance
        solar_active = solar_normalized[hour] * solar_capacity
        # Wind is relatively constant (slight increase in afternoon)
        wind_active = wind_capacity * (0.8 + 0.2 * math.sin(math.pi * hour / 24))

        # Coal adjusts: less when solar is active, more in evening peak
        evening_ramp = 0.0
        if 17 <= hour <= 22:
            evening_ramp = 0.15 * (1 - abs(hour - 19.5) / 3)

        effective_coal = max(0, base_coal - solar_active * 0.8 + evening_ramp)
        effective_gas = base_gas + evening_ramp * 0.3

        # Compute emission factor for this hour
        total_fossil = effective_coal + effective_gas
        if total_fossil > 0:
            emission = (effective_coal * EMISSION_FACTORS["coal"] +
                       effective_gas * EMISSION_FACTORS["gas"])
            # Weight by total generation (fossil portion determines intensity)
            carbon_intensity = emission * (total_fossil / (total_fossil + solar_active + wind_active + 0.15))
        else:
            carbon_intensity = 50  # Near-zero but not exactly zero

        hourly.append({
            "hour": hour,
            "carbon_intensity_gco2_kwh": round(carbon_intensity, 1),
            "solar_share_percent": round(solar_active * 100, 1),
            "coal_share_percent": round(effective_coal * 100, 1),
            "is_clean": carbon_intensity < 400,
        })

    return hourly


# City to state mapping for convenience
CITY_TO_STATE = {
    "chennai": "tamil_nadu", "coimbatore": "tamil_nadu",
    "mumbai": "maharashtra", "pune": "maharashtra", "nagpur": "maharashtra",
    "bangalore": "karnataka", "bengaluru": "karnataka",
    "delhi": "delhi", "new delhi": "delhi",
    "hyderabad": "telangana",
    "ahmedabad": "gujarat",
    "jaipur": "rajasthan",
    "kolkata": "west_bengal",
    "lucknow": "uttar_pradesh",
    "vizag": "telangana", "visakhapatnam": "telangana",
}

# Approximate state center coordinates for solar lookup
STATE_COORDS = {
    "tamil_nadu": (11.1, 78.6),
    "maharashtra": (19.6, 75.0),
    "karnataka": (15.3, 75.7),
    "delhi": (28.6, 77.2),
    "gujarat": (22.3, 71.2),
    "rajasthan": (27.0, 74.2),
    "telangana": (18.1, 79.0),
    "west_bengal": (22.9, 87.8),
    "uttar_pradesh": (26.8, 80.9),
}


@mcp.tool()
def get_carbon_intensity(location: str) -> dict:
    """Get hourly grid carbon intensity forecast for tomorrow for an Indian state or city.
    Uses live solar irradiance data combined with state generation mix to estimate
    real-time carbon intensity. Identifies clean and dirty hours for the optimizer.

    Args:
        location: Indian state name (e.g., "tamil_nadu") or city name (e.g., "Chennai")
    """
    # Resolve location to state
    location_lower = location.lower().strip().replace(" ", "_")

    if location_lower in CITY_TO_STATE:
        state = CITY_TO_STATE[location_lower]
    elif location_lower in STATE_ENERGY_MIX:
        state = location_lower
    else:
        return {
            "error": f"Unknown location: {location}. Supported states: {list(STATE_ENERGY_MIX.keys())}. "
                     f"Supported cities: {list(CITY_TO_STATE.keys())}"
        }

    state_mix = STATE_ENERGY_MIX[state]
    coords = STATE_COORDS.get(state, (20.0, 78.0))

    # Get live solar availability
    solar_curve = _get_solar_availability(coords[0], coords[1])

    # Compute hourly intensity
    hourly = _compute_hourly_carbon_intensity(state_mix, solar_curve)

    # Summary
    intensities = [h["carbon_intensity_gco2_kwh"] for h in hourly]
    clean_hours = [h["hour"] for h in hourly if h["is_clean"]]
    dirty_hours = [h["hour"] for h in hourly if not h["is_clean"] and h["carbon_intensity_gco2_kwh"] > 600]

    forecast_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    return {
        "state": state,
        "date": forecast_date,
        "hourly": hourly,
        "summary": {
            "avg_intensity_gco2_kwh": round(sum(intensities) / len(intensities), 1),
            "min_intensity_gco2_kwh": round(min(intensities), 1),
            "max_intensity_gco2_kwh": round(max(intensities), 1),
            "clean_hours": clean_hours,
            "dirty_hours": dirty_hours,
            "cleanest_hour": intensities.index(min(intensities)),
            "dirtiest_hour": intensities.index(max(intensities)),
        },
        "generation_mix": state_mix,
        "source": "CEA generation mix + live solar (open-meteo.com)",
    }


@mcp.tool()
def get_state_energy_mix(state: str) -> dict:
    """Get the electricity generation mix breakdown for an Indian state.
    Shows percentage of coal, gas, solar, wind, hydro, and nuclear.

    Args:
        state: Indian state name (e.g., "tamil_nadu", "maharashtra", "karnataka")
    """
    state_lower = state.lower().strip().replace(" ", "_")

    if state_lower not in STATE_ENERGY_MIX:
        return {
            "error": f"Unknown state: {state}. Available: {list(STATE_ENERGY_MIX.keys())}"
        }

    mix = STATE_ENERGY_MIX[state_lower]
    renewable_percent = mix["solar_percent"] + mix["wind_percent"] + mix["hydro_percent"]

    return {
        "state": state_lower,
        "generation_mix": mix,
        "renewable_percent": renewable_percent,
        "fossil_percent": mix["coal_percent"] + mix["gas_percent"],
        "source": "CEA Monthly Reports (approximation)",
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
