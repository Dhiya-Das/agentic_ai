"""
Microgrid Tools with LangChain @tool decorators.

These tools are registered for LLM function-calling. The agents autonomously
decide which tools to invoke based on the user's query context.
"""

import json
import math
import random
from pathlib import Path
from datetime import datetime, timedelta

import requests
from langchain_core.tools import tool

DATA_DIR = Path(__file__).parent.parent.parent / "data"


@tool
def get_weather_and_solar_forecast(latitude: float = 13.08, longitude: float = 80.27) -> dict:
    """Fetch tomorrow's hourly weather and solar generation forecast from Open-Meteo API.
    Returns temperature, solar radiation, cloud cover, wind speed, and estimated solar
    generation for a 500 kW rooftop system. Use this to understand temperature extremes,
    heatwave conditions, and available solar energy.

    Args:
        latitude: Location latitude (default: Chennai, India)
        longitude: Location longitude (default: Chennai, India)
    """
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": ",".join([
            "temperature_2m",
            "relative_humidity_2m",
            "direct_radiation",
            "diffuse_radiation",
            "global_tilted_irradiance",
            "wind_speed_10m",
            "cloud_cover",
        ]),
        "timezone": "Asia/Kolkata",
        "forecast_days": 3,
    }

    response = requests.get(
        "https://api.open-meteo.com/v1/forecast", params=params, timeout=15
    )
    response.raise_for_status()
    data = response.json()

    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    hourly = data.get("hourly", {})
    times = hourly.get("time", [])
    tomorrow_indices = [i for i, t in enumerate(times) if t.startswith(tomorrow)]

    tomorrow_data = {}
    for key in hourly:
        tomorrow_data[key] = [hourly[key][i] for i in tomorrow_indices]

    # Estimate solar generation (500 kW rooftop)
    panel_capacity_kw = 500
    performance_ratio = 0.75
    gti = tomorrow_data.get(
        "global_tilted_irradiance", tomorrow_data.get("direct_radiation", [])
    )

    solar_generation = []
    for rad in gti:
        gen = panel_capacity_kw * (rad / 1000) * performance_ratio
        solar_generation.append(round(max(0, gen), 1))

    tomorrow_data["estimated_solar_generation_kw"] = solar_generation
    tomorrow_data["panel_capacity_kw"] = panel_capacity_kw

    max_temp = max(tomorrow_data.get("temperature_2m", [0]))
    max_solar = max(solar_generation) if solar_generation else 0
    total_solar_kwh = sum(solar_generation)

    return {
        "date": tomorrow,
        "location": {"latitude": latitude, "longitude": longitude},
        "summary": {
            "max_temperature_c": max_temp,
            "min_temperature_c": min(tomorrow_data.get("temperature_2m", [0])),
            "peak_solar_generation_kw": max_solar,
            "total_solar_generation_kwh": round(total_solar_kwh, 0),
            "is_heatwave": max_temp > 40,
        },
        "hourly": tomorrow_data,
    }


@tool
def get_utility_tariff_rates(utility: str = "tangedco") -> dict:
    """Get Time-of-Day electricity tariff structure for the facility's utility.
    Returns hourly pricing slots with rate per kWh, multipliers, and analysis
    of cheapest/most expensive periods. Use this to identify cost optimization windows.

    Args:
        utility: Utility name - 'tangedco' (Tamil Nadu) or 'msedcl' (Maharashtra)
    """
    tariff_map = {
        "tangedco": DATA_DIR / "tariffs" / "tangedco_industrial_tariff.json",
        "msedcl": DATA_DIR / "tariffs" / "msedcl_industrial_tariff.json",
    }

    tariff_file = tariff_map.get(utility, tariff_map["tangedco"])
    with open(tariff_file) as f:
        tariff = json.load(f)

    cheapest = min(tariff["schedule"], key=lambda x: x["multiplier"])
    most_expensive = max(tariff["schedule"], key=lambda x: x["multiplier"])

    tariff["analysis"] = {
        "cheapest_slot": cheapest["hours"],
        "cheapest_rate": cheapest["rate_per_kWh"],
        "most_expensive_slot": most_expensive["hours"],
        "most_expensive_rate": most_expensive["rate_per_kWh"],
        "peak_to_offpeak_ratio": round(
            most_expensive["multiplier"] / cheapest["multiplier"], 2
        ),
    }

    return tariff


@tool
def get_factory_baseline_load(date: str = None, ambient_temps: list = None) -> dict:
    """Get the factory's baseline energy consumption profile for a given day.
    Simulates a 2 MW peak demand manufacturing plant with 3-shift operations.
    HVAC load adjusts automatically based on ambient temperatures.

    Args:
        date: Target date in YYYY-MM-DD format. Defaults to tomorrow.
        ambient_temps: List of 24 hourly temperatures (Celsius) affecting HVAC load. If not provided, generates a heatwave profile.
    """
    if date is None:
        date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    base_load_kw = 800
    peak_load_kw = 2000
    hvac_sensitivity = 0.15

    if ambient_temps is None:
        ambient_temps = []
        for hour in range(24):
            base = 36.0
            amplitude = 8.0
            phase = (hour - 14) * math.pi / 12
            temp = base - amplitude * math.cos(phase * 0.9)
            temp += random.uniform(-0.5, 0.5)
            ambient_temps.append(round(temp, 1))

    hourly_load = []
    for hour in range(24):
        temp = ambient_temps[hour] if hour < len(ambient_temps) else 35.0

        if 6 <= hour < 14:
            production_factor = 0.95
            shift = "Shift_A"
        elif 14 <= hour < 22:
            production_factor = 0.90
            shift = "Shift_B"
        else:
            production_factor = 0.35
            shift = "Shift_C"

        comfort_threshold = 28.0
        hvac_load = max(0, (temp - comfort_threshold) * hvac_sensitivity * peak_load_kw)

        machinery_kw = base_load_kw + (peak_load_kw - base_load_kw) * production_factor
        lighting_kw = 50 if 6 <= hour <= 18 else 120
        auxiliary_kw = 80 + 120 * production_factor

        total_kw = (machinery_kw + hvac_load + lighting_kw + auxiliary_kw) * (
            1 + random.uniform(-0.03, 0.03)
        )

        hourly_load.append({
            "time": f"{date}T{hour:02d}:00",
            "hour": hour,
            "total_load_kw": round(total_kw, 1),
            "machinery_kw": round(machinery_kw, 1),
            "hvac_cooling_kw": round(hvac_load, 1),
            "lighting_kw": round(lighting_kw, 1),
            "auxiliary_kw": round(auxiliary_kw, 1),
            "ambient_temp_c": temp,
            "shift": shift,
        })

    return {
        "date": date,
        "summary": {
            "total_consumption_kwh": round(
                sum(h["total_load_kw"] for h in hourly_load), 0
            ),
            "peak_demand_kw": round(
                max(h["total_load_kw"] for h in hourly_load), 0
            ),
            "peak_hvac_kw": round(
                max(h["hvac_cooling_kw"] for h in hourly_load), 0
            ),
            "peak_hour": max(hourly_load, key=lambda x: x["total_load_kw"])["hour"],
        },
        "hourly": hourly_load,
    }


@tool
def get_grid_carbon_intensity(state: str = "tamil_nadu", is_heatwave: bool = True) -> dict:
    """Get hourly grid carbon intensity for the facility's state grid.
    Models coal-heavy evening ramp-up and clean solar daytime. Use this to identify
    the cleanest and dirtiest hours for emission optimization.

    Args:
        state: Indian state grid - 'tamil_nadu', 'maharashtra', or 'gujarat'
        is_heatwave: If True, increases evening coal dependency (more peaker plants)
    """
    emission_factors = {
        "coal": 950, "gas": 450, "solar": 0, "wind": 0, "hydro": 0, "nuclear": 0
    }

    grid_profiles = {
        "tamil_nadu": {
            "solar_peak": {
                "coal": 0.35, "gas": 0.05, "solar": 0.35,
                "wind": 0.15, "hydro": 0.05, "nuclear": 0.05,
            },
            "evening_peak": {
                "coal": 0.70, "gas": 0.10, "solar": 0.0,
                "wind": 0.08, "hydro": 0.05, "nuclear": 0.07,
            },
            "off_peak": {
                "coal": 0.55, "gas": 0.05, "solar": 0.0,
                "wind": 0.20, "hydro": 0.10, "nuclear": 0.10,
            },
        },
    }

    profile = grid_profiles.get(state, grid_profiles["tamil_nadu"])
    heatwave_boost = 0.08 if is_heatwave else 0.0
    date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    hourly = []
    for hour in range(24):
        if 9 <= hour <= 15:
            mix = profile["solar_peak"].copy()
        elif 17 <= hour <= 22:
            mix = profile["evening_peak"].copy()
            mix["coal"] = min(0.85, mix["coal"] + heatwave_boost)
        else:
            mix = profile["off_peak"].copy()

        total = sum(mix.values())
        mix = {k: v / total for k, v in mix.items()}

        carbon_intensity = sum(
            mix.get(s, 0) * emission_factors[s] for s in emission_factors
        )
        carbon_intensity *= 1 + random.uniform(-0.03, 0.03)

        hourly.append({
            "time": f"{date}T{hour:02d}:00",
            "hour": hour,
            "carbon_intensity_gCO2_per_kwh": round(carbon_intensity, 1),
            "is_clean": carbon_intensity < 500,
            "is_dirty": carbon_intensity > 650,
            "dominant_source": max(mix, key=mix.get),
        })

    clean_hours = [h for h in hourly if h["is_clean"]]
    dirty_hours = [h for h in hourly if h["is_dirty"]]

    return {
        "date": date,
        "state": state,
        "summary": {
            "cleanest_hour": min(
                hourly, key=lambda x: x["carbon_intensity_gCO2_per_kwh"]
            )["hour"],
            "dirtiest_hour": max(
                hourly, key=lambda x: x["carbon_intensity_gCO2_per_kwh"]
            )["hour"],
            "clean_hours": [h["hour"] for h in clean_hours],
            "dirty_hours": [h["hour"] for h in dirty_hours],
            "avg_clean_gCO2": round(
                sum(h["carbon_intensity_gCO2_per_kwh"] for h in clean_hours)
                / max(len(clean_hours), 1),
                1,
            ),
            "avg_dirty_gCO2": round(
                sum(h["carbon_intensity_gCO2_per_kwh"] for h in dirty_hours)
                / max(len(dirty_hours), 1),
                1,
            ),
        },
        "hourly": hourly,
    }


@tool
def get_battery_state() -> dict:
    """Get current battery storage system state including capacity, state of charge,
    and charge/discharge rate limits. Use this to understand available energy reserves
    and operational constraints for dispatch planning."""
    return {
        "battery_capacity_kwh": 2000,
        "current_soc_percent": 45.0,
        "current_soc_kwh": 900.0,
        "max_charge_rate_kw": 500,
        "max_discharge_rate_kw": 750,
        "min_soc_percent": 20.0,
        "min_soc_kwh": 400.0,
        "usable_kwh": 500.0,
        "chemistry": "LFP",
        "round_trip_efficiency": 0.92,
    }


@tool
def simulate_battery_dispatch(
    charge_schedule: list[dict], discharge_schedule: list[dict]
) -> dict:
    """Simulate a battery charge/discharge schedule over 24 hours and verify safety.
    Returns the SoC trajectory, final state, and any constraint violations.
    CRITICAL: Battery must never drop below 20% SoC (400 kWh).

    Args:
        charge_schedule: List of {\"hour\": int, \"rate_kw\": float} for charging periods
        discharge_schedule: List of {\"hour\": int, \"rate_kw\": float} for discharging periods
    """
    battery = {
        "battery_capacity_kwh": 2000,
        "current_soc_kwh": 900.0,
        "max_charge_rate_kw": 500,
        "max_discharge_rate_kw": 750,
        "min_soc_kwh": 400.0,
        "round_trip_efficiency": 0.92,
    }

    soc_kwh = battery["current_soc_kwh"]
    capacity = battery["battery_capacity_kwh"]
    min_soc = battery["min_soc_kwh"]
    efficiency = battery["round_trip_efficiency"]

    trajectory = []
    violations = []

    for hour in range(24):
        charge = next((c["rate_kw"] for c in charge_schedule if c["hour"] == hour), 0)
        discharge = next(
            (d["rate_kw"] for d in discharge_schedule if d["hour"] == hour), 0
        )

        if charge > battery["max_charge_rate_kw"]:
            violations.append(
                f"Hour {hour}: Charge rate {charge} kW exceeds max {battery['max_charge_rate_kw']} kW"
            )
            charge = battery["max_charge_rate_kw"]

        if discharge > battery["max_discharge_rate_kw"]:
            violations.append(
                f"Hour {hour}: Discharge rate {discharge} kW exceeds max {battery['max_discharge_rate_kw']} kW"
            )
            discharge = battery["max_discharge_rate_kw"]

        net_kwh = (charge * efficiency) - discharge
        soc_kwh = max(0, min(capacity, soc_kwh + net_kwh))

        if soc_kwh < min_soc:
            violations.append(
                f"Hour {hour}: SoC {soc_kwh:.0f} kWh drops below minimum {min_soc:.0f} kWh (20%)"
            )
            soc_kwh = min_soc

        trajectory.append({
            "hour": hour,
            "charge_kw": charge,
            "discharge_kw": discharge,
            "soc_kwh": round(soc_kwh, 1),
            "soc_percent": round(soc_kwh / capacity * 100, 1),
        })

    return {
        "trajectory": trajectory,
        "final_soc_percent": trajectory[-1]["soc_percent"],
        "min_soc_reached_percent": min(t["soc_percent"] for t in trajectory),
        "violations": violations,
        "is_safe": len(violations) == 0,
        "total_charged_kwh": sum(t["charge_kw"] for t in trajectory),
        "total_discharged_kwh": sum(t["discharge_kw"] for t in trajectory),
    }


# Tool collections for different agents
DATA_RETRIEVAL_TOOLS = [
    get_weather_and_solar_forecast,
    get_utility_tariff_rates,
    get_factory_baseline_load,
    get_grid_carbon_intensity,
    get_battery_state,
]

OPTIMIZATION_TOOLS = [
    simulate_battery_dispatch,
    get_battery_state,
]
