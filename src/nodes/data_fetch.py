# -*- coding: utf-8 -*-
"""
Data Fetch Nodes — Individual graph nodes for LangGraph-native parallelism.

Each fetch function is a separate graph node. The orchestrator uses Send() to
dispatch them in parallel. LangGraph manages the fan-out/fan-in natively —
no ThreadPoolExecutor needed.

- Weather & Carbon: LIVE data via MCP servers (FastMCP + stdio)
- Tariff & Battery: Local tools (static/simulated)
- Load: Runs in post_fetch after fan-in (depends on weather temps)
"""

import asyncio
import concurrent.futures
import json as _json

from src.state import GraphState
from src.mcp_client import get_weather_tools, get_carbon_tools
from src.tools.tools import (
    get_utility_tariff_rates,
    get_factory_baseline_load,
    get_battery_state,
)


# --- MCP Result Parser ---

def _parse_mcp_result(raw) -> dict:
    """Parse MCP tool result into a dict. Handles:
    - dict (already parsed)
    - str (JSON string)
    - list of content blocks [{'type': 'text', 'text': '...'}]
    """
    if isinstance(raw, dict):
        return raw

    if isinstance(raw, list):
        for block in raw:
            if isinstance(block, dict) and block.get("type") == "text":
                try:
                    return _json.loads(block["text"])
                except (_json.JSONDecodeError, KeyError):
                    continue
        return {"raw": raw}

    if isinstance(raw, str):
        try:
            return _json.loads(raw)
        except _json.JSONDecodeError:
            return {"raw": raw}

    return {"raw": str(raw)}


def _run_async(coro):
    """Run an async coroutine from sync context."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(asyncio.run, coro).result()
        else:
            return loop.run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


# --- Individual Fetch Nodes (each is a separate LangGraph node) ---
# The orchestrator dispatches these via Send() — LangGraph runs them in parallel.

def fetch_weather_node(state: GraphState) -> dict:
    """Fetch LIVE weather + solar via MCP Weather Server."""
    city = state.get("city", "chennai")
    print(f"  │")
    print(f"  ├─ ☀️  [FETCH] Weather & Solar")
    print(f"  │  ├─ Source  : MCP Weather Server (Open-Meteo API)")
    print(f"  │  ├─ City    : {city}")
    print(f"  │  ├─ Status  : Connecting to MCP server...")

    async def _fetch():
        async with get_weather_tools() as tools:
            weather_tool = next((t for t in tools if t.name == "get_weather_forecast"), None)
            solar_tool = next((t for t in tools if t.name == "get_solar_forecast"), None)

            if not weather_tool:
                return {"error": "Weather tool not found"}

            weather_raw = await weather_tool.ainvoke({"city": city})
            weather_data = _parse_mcp_result(weather_raw)

            if solar_tool:
                solar_raw = await solar_tool.ainvoke({"city": city})
                solar_data = _parse_mcp_result(solar_raw)
                if isinstance(solar_data, dict) and "error" not in solar_data:
                    weather_data["solar"] = solar_data
                    if "summary" in weather_data:
                        weather_data["summary"]["total_solar_generation_kwh"] = solar_data.get("summary", {}).get("total_generation_kwh", 0)
                        weather_data["summary"]["peak_solar_generation_kw"] = solar_data.get("summary", {}).get("peak_generation_kw", 0)

            return weather_data

    result = _run_async(_fetch())
    if isinstance(result, dict) and "summary" in result:
        s = result["summary"]
        print(f"  │  ├─ Result  : ✅ Success")
        print(f"  │  │  Max temp     : {s.get('max_temperature_c', '?')}°C")
        print(f"  │  │  Solar gen    : {s.get('total_solar_generation_kwh', '?')} kWh")
        print(f"  │  │  Peak solar   : {s.get('peak_solar_generation_kw', '?')} kW")
        print(f"  │  │  Heatwave     : {s.get('is_heatwave', '?')}")
        print(f"  │  └─ Source  : {result.get('source', 'MCP Live')}")
    else:
        print(f"  │  └─ Result  : ⚠️ Issue — {result}")

    return {"weather_data": result}


def fetch_tariff_node(state: GraphState) -> dict:
    """Fetch electricity tariff rates (local, static)."""
    print(f"  │")
    print(f"  ├─ 💰 [FETCH] Electricity Tariff")
    print(f"  │  ├─ Source  : Local JSON (TANGEDCO)")
    result = get_utility_tariff_rates.invoke({"utility": "tangedco"})
    print(f"  │  ├─ Result  : ✅ Success")
    print(f"  │  │  Cheapest   : ₹{result['analysis']['cheapest_rate']}/kWh ({result['analysis']['cheapest_slot']})")
    print(f"  │  │  Expensive  : ₹{result['analysis']['most_expensive_rate']}/kWh ({result['analysis']['most_expensive_slot']})")
    print(f"  │  └─ Peak/Off-peak ratio: {result['analysis'].get('peak_to_offpeak_ratio', '?')}x")
    return {"tariff_data": result}


def fetch_carbon_node(state: GraphState) -> dict:
    """Fetch LIVE carbon intensity via MCP Carbon Server."""
    city = state.get("city", "chennai")
    print(f"  │")
    print(f"  ├─ 🌍 [FETCH] Grid Carbon Intensity")
    print(f"  │  ├─ Source  : MCP Carbon Server (Grid Mix API)")
    print(f"  │  ├─ City    : {city}")
    print(f"  │  ├─ Status  : Connecting to MCP server...")

    async def _fetch():
        async with get_carbon_tools() as tools:
            carbon_tool = next((t for t in tools if t.name == "get_carbon_intensity"), None)
            if not carbon_tool:
                return {"error": "Carbon tool not found"}
            raw = await carbon_tool.ainvoke({"location": city})
            return _parse_mcp_result(raw)

    result = _run_async(_fetch())
    if isinstance(result, dict) and "summary" in result:
        print(f"  │  ├─ Result  : ✅ Success")
        print(f"  │  │  Clean hours : {result['summary'].get('clean_hours', '?')}")
        print(f"  │  │  Dirty hours : {result['summary'].get('dirty_hours', '?')}")
        print(f"  │  └─ Source  : {result.get('source', 'MCP Live')}")
    else:
        print(f"  │  └─ Result  : ⚠️ Issue — {result}")

    return {"carbon_data": result}


def fetch_battery_node(state: GraphState) -> dict:
    """Fetch current battery state (local, simulated)."""
    print(f"  │")
    print(f"  ├─ 🔋 [FETCH] Battery State")
    print(f"  │  ├─ Source  : Local (simulated)")
    result = get_battery_state.invoke({})
    print(f"  │  ├─ Result  : ✅ Success")
    print(f"  │  │  SoC        : {result['current_soc_percent']}% ({result['current_soc_kwh']} kWh)")
    print(f"  │  │  Usable     : {result['usable_kwh']} kWh")
    print(f"  │  │  Capacity   : {result['battery_capacity_kwh']} kWh")
    print(f"  │  └─ Chemistry : {result.get('chemistry', 'LFP')}")
    return {"battery_data": result}


# --- Post-Fetch Node (fan-in point) ---

def post_fetch_node(state: GraphState) -> dict:
    """
    Fan-in aggregation point. Runs after ALL parallel fetch nodes complete.
    
    Responsibilities:
    1. Generate factory load profile if needed (depends on weather temps)
    2. Print summary of what was fetched
    """
    data_needed = state.get("data_needed", [])

    print(f"\n")
    print("│" + "─" * 76 + "│")
    print("│" + "  📦 STEP 4: POST-FETCH (Fan-in Aggregation)".ljust(76) + "│")
    print("│" + "  All parallel fetches complete — aggregating results".ljust(76) + "│")
    print("│" + "─" * 76 + "│")

    # Generate load if needed (depends on weather)
    if "load" in data_needed:
        print("  ├─ 🏭 [GENERATE] Factory Load Profile")
        print("  │  ├─ Source  : Local (temp-adjusted simulation)")
        print("  │  ├─ Status  : Generating with ambient temperature data...")

        temps = None
        date = None
        weather = state.get("weather_data")
        if weather and isinstance(weather, dict):
            hourly = weather.get("hourly", {})
            temps = hourly.get("temperature_2m")
            date = weather.get("date")

        invoke_args = {}
        if date:
            invoke_args["date"] = date
        if temps:
            invoke_args["ambient_temps"] = temps

        load_result = get_factory_baseline_load.invoke(invoke_args)
        print(f"  │  ├─ Result  : ✅ Success")
        print(f"  │  │  Peak demand  : {load_result['summary']['peak_demand_kw']} kW (hour {load_result['summary']['peak_hour']})")
        print(f"  │  │  Total energy : {load_result['summary']['total_consumption_kwh']} kWh")
        print(f"  │  └─ Peak HVAC   : {load_result['summary'].get('peak_hvac_kw', '?')} kW")
        print("  └─ Aggregation complete")
        return {"load_data": load_result}

    print("  └─ Aggregation complete (no load generation needed)")
    return {}
