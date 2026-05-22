"""
Data Analyzer Node.

LLM-powered analysis of all gathered data. Identifies patterns, conflicts,
and opportunities that the Optimization Agent needs.
"""

import json

from langchain_core.messages import HumanMessage, SystemMessage

from src.state import GraphState
from src.llm import get_llm


DATA_ANALYZER_SYSTEM_PROMPT = """You are the Data Analyzer for a Microgrid Optimization system at an industrial manufacturing facility in India.

You have been provided with raw data from all monitoring sources. Your job is to produce a concise structured analysis highlighting:

1. **Critical Time Windows**: When do price spikes, heatwave peaks, and high-carbon periods overlap?
2. **Opportunities**: When is electricity cheapest? When is solar highest? When is the grid cleanest?
3. **Conflicts**: Where do cost optimization and carbon optimization conflict?
4. **Constraints**: What must the Optimization Agent absolutely respect?

Be precise with hours and numbers. The Optimization Agent will use your analysis to build the dispatch strategy."""


def data_analyzer_node(state: GraphState) -> dict:
    """Analyze all fetched data and produce a structured summary for the optimizer."""
    print("\n📊 DATA ANALYZER")
    print("-" * 40)
    print("  🤖 Analyzing data patterns and conflicts...")

    weather = state.get("weather_data", {})
    tariff = state.get("tariff_data", {})
    load = state.get("load_data", {})
    carbon = state.get("carbon_data", {})
    battery = state.get("battery_data", {})

    # Build compact data context for downstream use
    data_context = {
        "weather": weather.get("summary", {}),
        "solar_generation": {
            "total_kwh": weather.get("summary", {}).get("total_solar_generation_kwh"),
            "peak_kw": weather.get("summary", {}).get("peak_solar_generation_kw"),
        },
        "tariff": {
            "utility": tariff.get("utility", "tangedco"),
            "cheapest_slot": tariff.get("analysis", {}).get("cheapest_slot"),
            "cheapest_rate": tariff.get("analysis", {}).get("cheapest_rate"),
            "most_expensive_slot": tariff.get("analysis", {}).get("most_expensive_slot"),
            "most_expensive_rate": tariff.get("analysis", {}).get("most_expensive_rate"),
        },
        "factory_load": load.get("summary", {}),
        "carbon_intensity": carbon.get("summary", {}),
        "battery": battery,
    }

    # LLM analysis
    llm = get_llm(temperature=0.2, max_tokens=1500)

    messages = [
        SystemMessage(content=DATA_ANALYZER_SYSTEM_PROMPT),
        HumanMessage(content=f"""Original facility manager query: "{state['user_query']}"

Here is the complete data gathered from all sources:

**Weather & Solar Forecast ({weather.get('date', 'tomorrow')}):**
{json.dumps(weather.get('summary', {}), indent=2)}

**Tariff Structure:**
{json.dumps(tariff.get('analysis', {}), indent=2)}
Schedule: {json.dumps(tariff.get('schedule', []), indent=2)}

**Factory Load Profile:**
{json.dumps(load.get('summary', {}), indent=2)}

**Grid Carbon Intensity:**
{json.dumps(carbon.get('summary', {}), indent=2)}

**Battery Storage State:**
{json.dumps(battery, indent=2)}

Provide a structured analysis highlighting critical windows, opportunities, conflicts, and hard constraints."""),
    ]

    response = llm.invoke(messages)
    analysis = response.content

    print("  ✅ Data analysis complete")

    return {
        "data_analysis": analysis,
        "data_context": data_context,
    }
