"""
Optimization Agent Node — ReAct pattern with tool calling.

The LLM autonomously decides which tools to call (simulate_battery_dispatch,
get_battery_state) as it iteratively builds the optimal dispatch strategy.
"""

import json

from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage
from langgraph.prebuilt import create_react_agent

from src.state import GraphState
from src.llm import get_llm
from src.tools.tools import OPTIMIZATION_TOOLS


OPTIMIZATION_SYSTEM_PROMPT = """You are the Optimization Agent for a Microgrid system at an industrial manufacturing facility in India.

Your role is to formulate an actionable energy dispatch strategy that:
1. Minimizes electricity costs during peak pricing hours
2. Reduces carbon emissions by avoiding grid power during dirty hours
3. Maintains production continuity (factory MUST remain operational)
4. Keeps battery State of Charge (SoC) above 20% safety threshold at ALL times

AVAILABLE TOOLS:
- simulate_battery_dispatch: Test a charge/discharge schedule for safety violations
- get_battery_state: Check current battery parameters

STRATEGY LEVERS:
1. Pre-cooling: Reduce facility temperature during cheap/clean hours to build thermal mass
2. Battery charging: Charge during solar peak / cheap hours
3. Battery discharging: Use stored energy during expensive/dirty hours
4. Solar self-consumption: Maximize use of on-site solar generation
5. Load shifting: Reschedule non-critical loads to off-peak hours

WORKFLOW:
1. Analyze the data to identify the best strategy
2. Use simulate_battery_dispatch to verify your battery schedule is safe
3. If violations occur, adjust the schedule and re-simulate
4. Output the final verified strategy

OUTPUT FORMAT - Your FINAL response (after tool calls) MUST be this JSON:
{
  "strategy_name": "...",
  "executive_summary": "2-3 sentence summary",
  "actions": [
    {
      "phase": 1,
      "name": "Phase Name",
      "time_window": "HH:MM - HH:MM",
      "actions": ["action 1", "action 2"],
      "rationale": "why this helps"
    }
  ],
  "battery_schedule": {
    "charge": [{"hour": H, "rate_kw": R}, ...],
    "discharge": [{"hour": H, "rate_kw": R}, ...]
  },
  "projected_savings": {
    "cost_savings_inr": X,
    "cost_savings_percent": X,
    "emission_reduction_kgCO2": X,
    "emission_reduction_percent": X
  },
  "risks_and_mitigations": ["risk 1: mitigation"]
}

CONSTRAINTS (HARD - NEVER VIOLATE):
- Battery SoC must NEVER drop below 20% (400 kWh out of 2000 kWh)
- Production floor must remain fully operational at all times
- Extra operational cost must not exceed ₹2,000
- Max charge rate: 500 kW, Max discharge rate: 750 kW
- Battery round-trip efficiency: 92%"""


def optimization_agent_node(state: GraphState) -> dict:
    """Run the optimization agent with ReAct tool-calling loop."""
    print("\n")
    print("│" + "─" * 76 + "│")
    print("│" + "  🧮 STEP 6: OPTIMIZATION AGENT (ReAct Pattern)".ljust(76) + "│")
    print("│" + "  LLM autonomously calls tools to build dispatch strategy".ljust(76) + "│")
    print("│" + "─" * 76 + "│")
    retry_count = state.get("retry_count", 0)
    if retry_count > 0:
        print(f"  ├─ ⚠️  RETRY #{retry_count} (previous plan had violations)")
    print("  ├─ Available tools: simulate_battery_dispatch, get_battery_state")
    print("  ├─ Computing optimal dispatch strategy...")
    print("  ├─ Computing optimal dispatch strategy...")

    data_analysis = state.get("data_analysis", "")
    data_context = state.get("data_context", {})
    user_query = state["user_query"]

    # Include violation feedback if this is a retry
    violation_context = ""
    if state.get("guardrail_result") and not state["guardrail_result"].get("is_safe"):
        violations = state["guardrail_result"].get("violations", [])
        violation_context = f"""

⚠️ PREVIOUS ATTEMPT REJECTED - You must fix these violations:
{json.dumps(violations, indent=2)}

Adjust your strategy to avoid these constraint violations."""

    user_message = f"""Facility Manager's Request: "{user_query}"

DATA ANALYSIS:
{data_analysis}

KEY DATA POINTS:
- Battery: {json.dumps(data_context.get('battery', {}), indent=2)}
- Tariff: Cheapest at {data_context.get('tariff', {}).get('cheapest_rate')} INR/kWh ({data_context.get('tariff', {}).get('cheapest_slot')}), 
  Most expensive at {data_context.get('tariff', {}).get('most_expensive_rate')} INR/kWh ({data_context.get('tariff', {}).get('most_expensive_slot')})
- Solar: {data_context.get('solar_generation', {}).get('total_kwh')} kWh total, peak {data_context.get('solar_generation', {}).get('peak_kw')} kW
- Factory peak demand: {data_context.get('factory_load', {}).get('peak_demand_kw')} kW
- Weather: Max temp {data_context.get('weather', {}).get('max_temperature_c')}°C, Heatwave: {data_context.get('weather', {}).get('is_heatwave')}
- Carbon: Clean hours {data_context.get('carbon_intensity', {}).get('clean_hours')}, Dirty hours {data_context.get('carbon_intensity', {}).get('dirty_hours')}
{violation_context}

Use simulate_battery_dispatch to verify your battery schedule is safe before finalizing.
Provide your final strategy as the JSON format specified in your instructions."""

    # Create the ReAct agent
    llm = get_llm(temperature=0.3)
    agent = create_react_agent(llm, OPTIMIZATION_TOOLS, prompt=OPTIMIZATION_SYSTEM_PROMPT)

    print("  ├─ ReAct agent created, starting tool-calling loop...")
    print("  │")

    # Run the agent
    result = agent.invoke({"messages": [HumanMessage(content=user_message)]})

    # Log tool calls made by the agent
    tool_calls_made = []
    for msg in result["messages"]:
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for tc in msg.tool_calls:
                tool_calls_made.append(tc["name"])
        if isinstance(msg, ToolMessage):
            print(f"  │  🔧 Tool called: {msg.name}")

    if tool_calls_made:
        print(f"  ├─ Tool calls made: {tool_calls_made}")
    else:
        print(f"  ├─ No tool calls made (strategy generated directly)")

    # Extract final response from agent messages
    final_message = result["messages"][-1]
    strategy_text = final_message.content if hasattr(final_message, "content") else str(final_message)

    # Parse strategy JSON
    strategy = _parse_strategy(strategy_text)

    # Extract battery simulation from tool call results if available
    battery_sim = None
    for msg in result["messages"]:
        if isinstance(msg, ToolMessage) and msg.name == "simulate_battery_dispatch":
            try:
                battery_sim = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
            except (json.JSONDecodeError, TypeError):
                pass

    if strategy:
        print("  ├─ Strategy parsing: ✅ Valid JSON")
        print(f"  │  Strategy name: {strategy.get('strategy_name', 'N/A')}")
        if strategy.get('projected_savings'):
            savings = strategy['projected_savings']
            print(f"  │  Projected cost savings  : ₹{savings.get('cost_savings_inr', '?')} ({savings.get('cost_savings_percent', '?')}%)")
            print(f"  │  Projected CO₂ reduction : {savings.get('emission_reduction_kgCO2', '?')} kg ({savings.get('emission_reduction_percent', '?')}%)")
    else:
        print("  ├─ Strategy parsing: ⚠️ Raw text (JSON parsing failed)")

    if battery_sim:
        safe_icon = '✅' if battery_sim.get('is_safe') else '❌'
        print(f"  ├─ Battery simulation: Min SoC {battery_sim.get('min_soc_reached_percent', '?')}% | "
              f"Safe: {safe_icon}")

    print("  └─ Result: Optimization strategy formulated")

    return {
        "optimization_strategy": strategy,
        "optimization_strategy_raw": strategy_text,
        "battery_simulation": battery_sim,
        "messages": result["messages"],
    }


def _parse_strategy(text: str) -> dict | None:
    """Extract JSON strategy from LLM output."""
    try:
        if "```json" in text:
            json_str = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            json_str = text.split("```")[1].split("```")[0].strip()
        elif "{" in text:
            start = text.index("{")
            depth = 0
            end = start
            for i in range(start, len(text)):
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                    if depth == 0:
                        end = i + 1
                        break
            json_str = text[start:end]
        else:
            return None

        return json.loads(json_str)
    except (json.JSONDecodeError, ValueError, IndexError):
        return None
