"""
Response Generator Node.

Produces the final polished action plan for the facility manager.
"""

import json

from langchain_core.messages import HumanMessage, SystemMessage

from src.state import GraphState
from src.llm import get_llm


RESPONSE_SYSTEM_PROMPT = """You are the EcoStruxure AI Assistant presenting an optimized energy action plan to a Facility Manager.

Format the response as a clear, professional, and actionable operational plan:

## ⚡ Optimized Energy Action Plan

**Scenario:** [Brief description of the situation]

### Action Steps:
Present each phase as a numbered step with:
- Time window
- What to do
- Why (brief rationale)

### Projected Impact:
- Cost savings
- Emission reduction
- Safety status

### Guardrail Verification:
- Battery safety: ✅/❌
- Production continuity: ✅/❌
- Cost within budget: ✅/❌

Keep it concise and actionable. The facility manager needs to execute this plan, not read a thesis."""


def response_generator_node(state: GraphState) -> dict:
    """Generate the final polished action plan."""
    print("\n")
    print("│" + "─" * 76 + "│")
    print("│" + "  📋 STEP 8: RESPONSE GENERATOR (LLM Call)".ljust(76) + "│")
    print("│" + "  Formatting final action plan for facility manager".ljust(76) + "│")
    print("│" + "─" * 76 + "│")
    print("  ├─ Compiling optimization strategy into action plan...")

    strategy = state.get("optimization_strategy")
    battery_sim = state.get("battery_simulation")
    data_context = state.get("data_context", {})
    guardrail = state.get("guardrail_result", {})

    context_parts = [
        f"User query: {state['user_query']}",
        f"\nOptimization Strategy: {json.dumps(strategy, indent=2) if strategy else state.get('optimization_strategy_raw', 'N/A')}",
    ]

    if battery_sim:
        context_parts.append(
            f"\nBattery Simulation: Min SoC = {battery_sim.get('min_soc_reached_percent')}%, "
            f"Safe = {battery_sim.get('is_safe')}"
        )

    context_parts.append(
        f"\nData Context: Weather max {data_context.get('weather', {}).get('max_temperature_c', 'N/A')}°C, "
        f"Solar {data_context.get('solar_generation', {}).get('total_kwh', 'N/A')} kWh"
    )

    guardrail_status = "All constraints satisfied ✅" if guardrail.get("is_safe") else "Violations detected ⚠️"
    context_parts.append(f"\nGuardrail Status: {guardrail_status}")

    if guardrail.get("warnings"):
        context_parts.append(f"\nWarnings: {guardrail['warnings']}")

    llm = get_llm(temperature=0.3, max_tokens=2000)

    messages = [
        SystemMessage(content=RESPONSE_SYSTEM_PROMPT),
        HumanMessage(content="\n".join(context_parts)),
    ]

    response = llm.invoke(messages)

    print("  ├─ LLM formatting complete")
    print(f"  ├─ Response length: {len(response.content)} chars")
    print("  └─ Result: ✅ Action plan ready for delivery")

    return {
        "final_response": response.content,
        "status": "completed",
    }
