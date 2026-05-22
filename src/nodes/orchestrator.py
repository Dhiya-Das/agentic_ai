# -*- coding: utf-8 -*-
"""
Orchestrator (Supervisor) Node.

The "brain" of the system. Analyzes the user's query and produces an execution plan:
- What data sources are needed?
- Is this an optimization request or an informational query?
- What's the reasoning?

This follows the Plan-then-Execute pattern:
1. One LLM call to plan (this node)
2. Deterministic execution of the plan (downstream nodes)

The orchestrator does NOT hardcode paths — it dynamically decides based on query semantics.
"""

import json

from langchain_core.messages import HumanMessage, SystemMessage

from src.state import GraphState
from src.llm import get_llm


ORCHESTRATOR_SYSTEM_PROMPT = """You are the Supervisor Orchestrator for an industrial microgrid energy management system.

Your job is to analyze the user's query and create an execution plan. You decide:
1. What TYPE of request this is
2. What DATA SOURCES are needed
3. Which CITY/LOCATION the query is about
4. Whether OPTIMIZATION is required

QUERY TYPES:
- "optimization": User wants to plan, schedule, optimize, or get strategy recommendations.
  → Requires: data fetch → analysis → optimization agent → safety guardrails → action plan
  → Examples: "Optimize tomorrow's schedule", "Plan for the heatwave", "Minimize costs", "How should we dispatch battery?"

- "informational": User wants to check current status, view data, or ask a factual question.
  → Requires: only the relevant data fetch → direct answer
  → Examples: "What's our battery status?", "Show tariff rates", "What's the weather?", "Current solar generation?"

DATA SOURCES (only request what's relevant):
- "weather": Temperature forecast, solar radiation, heatwave detection, solar generation estimate
- "tariff": Electricity pricing by time-of-day, cheapest/expensive slots
- "load": Factory energy demand profile (needs weather for temperature adjustment)
- "carbon": Grid carbon intensity by hour, clean/dirty periods
- "battery": Current state of charge, capacity, charge/discharge rates

SUPPORTED CITIES: chennai, mumbai, delhi, bangalore, hyderabad, pune, ahmedabad, kolkata, jaipur, lucknow, coimbatore, nagpur, vizag

RULES:
- If "load" is needed, "weather" must also be included (load depends on temperature)
- For optimization, you typically need ALL data sources
- For informational queries, request ONLY what's asked about
- If no city is mentioned, default to "chennai" (primary facility)
- If user mentions a location outside India or not in our supported list, set city to "chennai" and note in reasoning

Respond with ONLY this JSON:
{
  "intent": "optimization" or "informational",
  "data_needed": ["list", "of", "needed", "sources"],
  "city": "city_name_lowercase",
  "reasoning": "one sentence explaining your routing decision"
}"""


def orchestrator_node(state: GraphState) -> dict:
    """
    Supervisor orchestrator — analyzes query and plans execution.
    
    This is the first LLM call in the pipeline. It decides the entire
    downstream execution path based on query understanding.
    """
    print("\n")
    print("│" + "─" * 76 + "│")
    print("│" + "  🧠 STEP 2: ORCHESTRATOR (Supervisor LLM Call)".ljust(76) + "│")
    print("│" + "  Deciding intent, data needs, and routing".ljust(76) + "│")
    print("│" + "─" * 76 + "│")
    print(f"  ├─ Input query: \"{state['user_query'][:60]}{'...' if len(state['user_query']) > 60 else ''}\"")
    print(f"  ├─ Calling LLM (temperature=0.0, max_tokens=200)...")

    llm = get_llm(temperature=0.0, max_tokens=200)

    messages = [
        SystemMessage(content=ORCHESTRATOR_SYSTEM_PROMPT),
        HumanMessage(content=f'User query: "{state["user_query"]}"'),
    ]

    response = llm.invoke(messages)
    content = response.content.strip()

    # Parse JSON response
    try:
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()
        plan = json.loads(content)
    except (json.JSONDecodeError, IndexError):
        # Default to full optimization if parsing fails
        plan = {
            "intent": "optimization",
            "data_needed": ["weather", "tariff", "load", "carbon", "battery"],
            "reasoning": "Could not parse plan — defaulting to full optimization pipeline",
        }

    print(f"  ├─ LLM responded. Parsing plan...")

    intent = plan.get("intent", "optimization")
    data_needed = plan.get("data_needed", ["weather", "tariff", "load", "carbon", "battery"])
    city = plan.get("city", "chennai")
    reasoning = plan.get("reasoning", "")

    # Enforce dependency: load requires weather
    if "load" in data_needed and "weather" not in data_needed:
        data_needed.append("weather")

    print(f"  │")
    print(f"  ├─ Execution Plan:")
    print(f"  │  ┌────────────────────────────────────────────")
    print(f"  │  │ Intent      : {intent.upper()}")
    print(f"  │  │ City        : {city}")
    print(f"  │  │ Data needed : {data_needed}")
    print(f"  │  │ Reasoning   : {reasoning}")
    print(f"  │  └────────────────────────────────────────────")
    print(f"  └─ Next: Dispatching parallel data fetch nodes")

    return {
        "intent": intent,
        "data_needed": data_needed,
        "city": city,
        "plan_reasoning": reasoning,
    }
