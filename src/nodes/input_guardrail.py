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

    print("\n")
    print("│" + "─" * 76 + "│")
    print("│" + "  🛡️  STEP 1: INPUT GUARDRAIL".ljust(76) + "│")
    print("│" + "  Rule-based validation (no LLM call)".ljust(76) + "│")
    print("│" + "─" * 76 + "│")
    print(f"  ├─ Checking: \"{user_query[:60]}{'...' if len(user_query) > 60 else ''}\"")

    if not user_query or not user_query.strip():
        print("  ├─ [CHECK] Empty input .............. ❌ FAILED")
        print("  └─ Result: REJECTED")
        return {
            "input_valid": False,
            "input_rejection_reason": "Empty input. Please provide an energy management query.",
            "status": "failed",
        }

    lower_input = user_query.lower()

    # Prompt injection detection
    print("  ├─ [CHECK] Prompt injection scan ..... ", end="")
    for pattern in BLOCKED_PATTERNS:
        if pattern in lower_input:
            print(f"❌ BLOCKED (pattern: '{pattern}')")
            print("  └─ Result: REJECTED")
            return {
                "input_valid": False,
                "input_rejection_reason": "Input rejected: potentially unsafe pattern detected.",
                "status": "failed",
            }
    print("✅ Clean")

    # Domain relevance check
    print("  ├─ [CHECK] Domain relevance ......... ", end="")
    matched_keywords = [kw for kw in ALLOWED_DOMAINS if kw in lower_input]
    if not matched_keywords:
        print("❌ No domain keywords found")
        print("  └─ Result: REJECTED")
        return {
            "input_valid": False,
            "input_rejection_reason": "Query appears unrelated to energy management or microgrid operations.",
            "status": "failed",
        }
    print(f"✅ Matched: {matched_keywords[:5]}")

    print("  └─ Result: ✅ PASSED — query is valid and domain-relevant")
    return {
        "input_valid": True,
        "input_rejection_reason": None,
    }
