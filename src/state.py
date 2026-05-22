"""
Graph State Schema for the Microgrid Optimization Agent.

Defines the shared typed state that flows through all LangGraph nodes.
Each node reads what it needs and writes its outputs to the state.
"""

from typing import Annotated, Optional
from typing_extensions import TypedDict

from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage


class GraphState(TypedDict):
    """Shared state across all graph nodes."""

    # Input
    user_query: str

    # Input guardrail
    input_valid: bool
    input_rejection_reason: Optional[str]

    # Orchestrator plan (supervisor decides what to execute)
    intent: Optional[str]  # "optimization" | "informational"
    data_needed: Optional[list[str]]  # subset of ["weather", "tariff", "load", "carbon", "battery"]
    city: Optional[str]  # resolved city for data fetching (default: "chennai")
    plan_reasoning: Optional[str]

    # Data fetching (each node writes its own key)
    weather_data: Optional[dict]
    tariff_data: Optional[dict]
    load_data: Optional[dict]
    carbon_data: Optional[dict]
    battery_data: Optional[dict]

    # Data analysis (LLM summary of all data)
    data_analysis: Optional[str]
    data_context: Optional[dict]

    # Optimization
    optimization_strategy: Optional[dict]
    optimization_strategy_raw: Optional[str]
    battery_simulation: Optional[dict]

    # Agent messages (for ReAct tool-calling loop)
    messages: Annotated[list[BaseMessage], add_messages]

    # Output guardrail
    guardrail_result: Optional[dict]

    # Final output
    final_response: Optional[str]

    # Control flow
    retry_count: int
    status: str
    error: Optional[str]
