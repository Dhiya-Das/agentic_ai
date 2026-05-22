# -*- coding: utf-8 -*-
"""
Direct Response Node.

For informational queries that don't need optimization.
Takes the fetched data and produces a direct answer using the LLM.
"""

import json

from langchain_core.messages import HumanMessage, SystemMessage

from src.state import GraphState
from src.llm import get_llm


DIRECT_RESPONSE_SYSTEM_PROMPT = """You are the EcoStruxure AI Assistant for an industrial microgrid facility.

The user asked an informational question. Answer it directly and concisely using the data provided.
Be specific with numbers, units, and time windows. Format clearly with bullet points or short paragraphs.
Do not suggest optimization actions unless explicitly asked — just present the facts."""


def direct_response_node(state: GraphState) -> dict:
    """Generate a direct factual response for informational queries."""
    print("\n")
    print("│" + "─" * 76 + "│")
    print("│" + "  💬 STEP 5: DIRECT RESPONSE (Informational Path)".ljust(76) + "│")
    print("│" + "  Answering factual query using fetched data".ljust(76) + "│")
    print("│" + "─" * 76 + "│")
    print(f"  ├─ Query: \"{state['user_query'][:60]}{'...' if len(state['user_query']) > 60 else ''}\"")
    print("  ├─ Generating informational response...")

    # Gather whatever data was fetched
    available_data = {}
    if state.get("weather_data"):
        available_data["weather"] = state["weather_data"].get("summary", {})
    if state.get("tariff_data"):
        available_data["tariff"] = state["tariff_data"].get("analysis", {})
        available_data["tariff_schedule"] = state["tariff_data"].get("schedule", [])
    if state.get("carbon_data"):
        available_data["carbon_intensity"] = state["carbon_data"].get("summary", {})
    if state.get("battery_data"):
        available_data["battery"] = state["battery_data"]
    if state.get("load_data"):
        available_data["factory_load"] = state["load_data"].get("summary", {})

    llm = get_llm(temperature=0.2, max_tokens=800)

    messages = [
        SystemMessage(content=DIRECT_RESPONSE_SYSTEM_PROMPT),
        HumanMessage(content=f"""User question: "{state['user_query']}"

Available data:
{json.dumps(available_data, indent=2)}

Answer the user's question directly using this data."""),
    ]

    response = llm.invoke(messages)
    print(f"  ├─ Response length: {len(response.content)} chars")
    print("  └─ Result: ✅ Informational response ready")

    return {
        "final_response": response.content,
        "status": "completed",
    }
