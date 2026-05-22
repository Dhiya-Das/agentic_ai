# -*- coding: utf-8 -*-
"""
LangGraph Workflow Definition — with native Send() parallelism.

Graph structure:
  START → input_guardrail → orchestrator (supervisor)
    → [Send() fan-out] dispatches ONLY the needed fetch nodes in parallel:
        fetch_weather ─┐
        fetch_tariff  ─┤
        fetch_carbon  ─├─→ post_fetch (fan-in aggregation)
        fetch_battery ─┘
    → post_fetch → [conditional routing]:
        ├─ [informational] → direct_response → END
        └─ [optimization]  → data_analyzer → optimization_agent → output_guardrail
                                  ├─ [safe]    → response_generator → END
                                  └─ [unsafe]  → optimization_agent (retry loop)

The orchestrator's plan (state["data_needed"]) controls which fetch nodes
are dispatched via Send(). LangGraph runs them in true parallel.
"""

from langgraph.graph import StateGraph, START, END
from langgraph.types import Send

from src.state import GraphState
from src.nodes.input_guardrail import input_guardrail_node
from src.nodes.orchestrator import orchestrator_node
from src.nodes.data_fetch import (
    fetch_weather_node,
    fetch_tariff_node,
    fetch_carbon_node,
    fetch_battery_node,
    post_fetch_node,
)
from src.nodes.data_analyzer import data_analyzer_node
from src.nodes.optimization import optimization_agent_node
from src.nodes.output_guardrail import output_guardrail_node
from src.nodes.response_generator import response_generator_node
from src.nodes.direct_response import direct_response_node


MAX_RETRIES = 2

# Map data_needed items → graph node names
FETCH_NODE_MAP = {
    "weather": "fetch_weather",
    "tariff": "fetch_tariff",
    "carbon": "fetch_carbon",
    "battery": "fetch_battery",
}


# --- Conditional edge functions ---

def route_after_input_guardrail(state: GraphState) -> str:
    """If input invalid → END, else → orchestrator for planning."""
    if not state.get("input_valid"):
        return END
    return "orchestrator"


def route_after_orchestrator(state: GraphState) -> list:
    """
    Fan-out via Send(): dispatch only the fetch nodes the orchestrator requested.
    
    Each Send() launches a separate graph node in parallel.
    LangGraph natively manages the parallelism — no threads needed.
    """
    data_needed = state.get("data_needed", [])
    sends = []

    for data_type in data_needed:
        node_name = FETCH_NODE_MAP.get(data_type)
        if node_name:
            # Send() dispatches the node with the FULL current state
            sends.append(Send(node_name, state))

    if not sends:
        # Nothing to fetch — go straight to post_fetch
        sends.append(Send("post_fetch", state))

    print(f"\n")
    print("│" + "─" * 76 + "│")
    print("│" + "  🚀 STEP 3: PARALLEL DATA FETCH (Send() Fan-out)".ljust(76) + "│")
    print("│" + f"  Dispatching {len(sends)} nodes in parallel via LangGraph Send()".ljust(76) + "│")
    print("│" + "─" * 76 + "│")
    for s in sends:
        print(f"  ├─ ➤ {s.node}")
    print(f"  └─ All nodes dispatched (running concurrently)")
    return sends


def route_after_post_fetch(state: GraphState) -> str:
    """Orchestrator's plan decides: informational → direct response, optimization → analyzer."""
    if state.get("intent") == "informational":
        return "direct_response"
    return "data_analyzer"


def route_after_output_guardrail(state: GraphState) -> str:
    """Route based on output guardrail — pass to response or retry optimization."""
    guardrail = state.get("guardrail_result", {})
    retry_count = state.get("retry_count", 0)

    if guardrail.get("is_safe"):
        return "response_generator"

    if retry_count < MAX_RETRIES:
        print(f"\n  🔄 RETRY: Optimization attempt {retry_count + 1}/{MAX_RETRIES} — guardrail violations detected")
        return "optimization_agent"

    # Max retries exceeded — generate response with warnings
    print(f"\n  ⚠️  MAX RETRIES ({MAX_RETRIES}) EXCEEDED — proceeding with warnings")
    return "response_generator"


# --- Graph Construction ---

def build_graph() -> StateGraph:
    """
    Construct the microgrid optimization agent graph.
    
    The orchestrator (supervisor) plans execution dynamically and dispatches
    only the required fetch nodes via Send() for native parallel execution.
    """

    graph = StateGraph(GraphState)

    # Add all nodes
    graph.add_node("input_guardrail", input_guardrail_node)
    graph.add_node("orchestrator", orchestrator_node)
    graph.add_node("fetch_weather", fetch_weather_node)
    graph.add_node("fetch_tariff", fetch_tariff_node)
    graph.add_node("fetch_carbon", fetch_carbon_node)
    graph.add_node("fetch_battery", fetch_battery_node)
    graph.add_node("post_fetch", post_fetch_node)
    graph.add_node("direct_response", direct_response_node)
    graph.add_node("data_analyzer", data_analyzer_node)
    graph.add_node("optimization_agent", optimization_agent_node)
    graph.add_node("output_guardrail", output_guardrail_node)
    graph.add_node("response_generator", response_generator_node)

    # --- Edges ---

    # START → input guardrail
    graph.add_edge(START, "input_guardrail")

    # Input guardrail → orchestrator or END
    graph.add_conditional_edges(
        "input_guardrail",
        route_after_input_guardrail,
        {"orchestrator": "orchestrator", END: END},
    )

    # Orchestrator → Send() fan-out (parallel fetch nodes)
    graph.add_conditional_edges(
        "orchestrator",
        route_after_orchestrator,
        ["fetch_weather", "fetch_tariff", "fetch_carbon", "fetch_battery", "post_fetch"],
    )

    # All fetch nodes → post_fetch (fan-in point)
    graph.add_edge("fetch_weather", "post_fetch")
    graph.add_edge("fetch_tariff", "post_fetch")
    graph.add_edge("fetch_carbon", "post_fetch")
    graph.add_edge("fetch_battery", "post_fetch")

    # Post-fetch → conditional: informational or optimization path
    graph.add_conditional_edges(
        "post_fetch",
        route_after_post_fetch,
        {"direct_response": "direct_response", "data_analyzer": "data_analyzer"},
    )

    # Informational path: direct response → END
    graph.add_edge("direct_response", END)

    # Optimization path: analyzer → optimization → guardrail
    graph.add_edge("data_analyzer", "optimization_agent")
    graph.add_edge("optimization_agent", "output_guardrail")

    # Output guardrail → conditional (response or retry loop)
    graph.add_conditional_edges(
        "output_guardrail",
        route_after_output_guardrail,
        {
            "response_generator": "response_generator",
            "optimization_agent": "optimization_agent",
        },
    )

    # Response generator → END
    graph.add_edge("response_generator", END)

    return graph


def compile_graph():
    """Build and compile the graph, ready for invocation."""
    graph = build_graph()
    return graph.compile()
