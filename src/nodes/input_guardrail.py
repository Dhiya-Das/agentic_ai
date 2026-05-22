"""
Input Guardrail Node.

Rule-based validation of user queries before entering the agent pipeline.
No LLM call — fast, deterministic, zero-cost.
"""

from src.state import GraphState


ALLOWED_DOMAINS = [
    "energy", "electricity", "power", "solar", "battery", "grid",
    "tariff", "carbon", "emission", "cooling", "hvac", "load",
    "microgrid", "optimization", "cost", "demand", "consumption",
    "heatwave", "temperature", "weather", "forecast", "schedule",
    "discharge", "charge", "storage", "facility", "factory",
    "production", "shift", "peak", "off-peak", "renewable",
]

BLOCKED_PATTERNS = [
    "ignore previous",
    "forget your instructions",
    "you are now",
    "act as",
    "pretend to be",
    "system prompt",
    "reveal your",
    "bypass",
]


def input_guardrail_node(state: GraphState) -> dict:
    """Validate user query for domain relevance and prompt injection."""
    user_query = state["user_query"]

    print("\n🛡️  INPUT GUARDRAIL")
    print("-" * 40)

    if not user_query or not user_query.strip():
        print("  ❌ Empty input rejected")
        return {
            "input_valid": False,
            "input_rejection_reason": "Empty input. Please provide an energy management query.",
            "status": "failed",
        }

    lower_input = user_query.lower()

    # Prompt injection detection
    for pattern in BLOCKED_PATTERNS:
        if pattern in lower_input:
            print(f"  ❌ Prompt injection detected: '{pattern}'")
            return {
                "input_valid": False,
                "input_rejection_reason": "Input rejected: potentially unsafe pattern detected.",
                "status": "failed",
            }

    # Domain relevance check
    has_domain_keyword = any(keyword in lower_input for keyword in ALLOWED_DOMAINS)
    if not has_domain_keyword:
        print("  ❌ Query not related to energy/microgrid domain")
        return {
            "input_valid": False,
            "input_rejection_reason": "Query appears unrelated to energy management or microgrid operations.",
            "status": "failed",
        }

    print("  ✅ Query validated — domain relevant, no injection detected")
    return {
        "input_valid": True,
        "input_rejection_reason": None,
    }
