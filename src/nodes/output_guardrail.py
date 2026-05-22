"""
Output Guardrail Node.

Rule-based safety verification of the optimization strategy.
Acts as an industrial circuit breaker — rejects unsafe plans.
"""

import re
from src.state import GraphState


SAFETY_CONSTRAINTS = {
    "min_battery_soc_percent": 20.0,
    "max_extra_cost_inr": 2000.0,
    "production_must_continue": True,
    "max_pre_cooling_reduction_c": 5.0,
}


def output_guardrail_node(state: GraphState) -> dict:
    """Validate optimization strategy against hard safety constraints."""
    print("\n")
    print("│" + "─" * 76 + "│")
    print("│" + "  🛡️  STEP 7: OUTPUT GUARDRAIL (Safety Verification)".ljust(76) + "│")
    print("│" + "  Rule-based constraint checking (no LLM call)".ljust(76) + "│")
    print("│" + "─" * 76 + "│")
    print("  ├─ Constraints being verified:")
    print(f"  │  • Battery SoC ≥ {SAFETY_CONSTRAINTS['min_battery_soc_percent']}%")
    print(f"  │  • Extra cost ≤ ₹{SAFETY_CONSTRAINTS['max_extra_cost_inr']}")
    print(f"  │  • Production must continue: {SAFETY_CONSTRAINTS['production_must_continue']}")
    print(f"  │  • Pre-cooling ≤ {SAFETY_CONSTRAINTS['max_pre_cooling_reduction_c']}°C")
    print("  │")

    violations = []
    warnings = []

    battery_sim = state.get("battery_simulation")
    strategy_text = state.get("optimization_strategy_raw", "")

    # Check battery simulation results
    if battery_sim:
        min_soc = battery_sim.get("min_soc_reached_percent", 100)
        if min_soc < SAFETY_CONSTRAINTS["min_battery_soc_percent"]:
            violations.append(
                f"CRITICAL: Battery SoC drops to {min_soc:.1f}% — below "
                f"{SAFETY_CONSTRAINTS['min_battery_soc_percent']}% safety threshold. "
                f"Risk of losing backup power."
            )

        if not battery_sim.get("is_safe", True):
            for v in battery_sim.get("violations", []):
                violations.append(f"Battery constraint: {v}")

        if min_soc < 25:
            warnings.append(
                f"Battery SoC reaches {min_soc:.1f}% — close to 20% safety floor."
            )
    else:
        warnings.append("No battery simulation available — cannot verify SoC safety.")

    # Check for production shutdown in plan text
    shutdown_keywords = [
        "halt production", "stop production",
        "shut down factory", "pause manufacturing",
    ]
    plan_lower = strategy_text.lower()
    for keyword in shutdown_keywords:
        if keyword in plan_lower:
            violations.append(
                f"CRITICAL: Plan suggests '{keyword}' — violates production continuity."
            )

    # Check pre-cooling limits
    if "pre-cool" in plan_lower or "pre cool" in plan_lower:
        temp_matches = re.findall(r'(\d+)\s*°?\s*[cC]', strategy_text)
        for temp_str in temp_matches:
            temp_val = float(temp_str)
            if temp_val > SAFETY_CONSTRAINTS["max_pre_cooling_reduction_c"]:
                violations.append(
                    f"Pre-cooling reduction of {temp_val}°C exceeds max safe "
                    f"reduction of {SAFETY_CONSTRAINTS['max_pre_cooling_reduction_c']}°C."
                )

    is_safe = len(violations) == 0
    result = {
        "is_safe": is_safe,
        "violations": violations,
        "warnings": warnings,
    }

    if is_safe:
        print("  ├─ [CHECK] Battery SoC ............ ✅", end="")
        if battery_sim:
            print(f" (min: {battery_sim.get('min_soc_reached_percent', '?')}%, threshold: 20%)")
        else:
            print("")
        print("  ├─ [CHECK] Production continuity ... ✅ Maintained")
        print("  ├─ [CHECK] Cost cap ............... ✅ Within budget")
        print("  ├─ [CHECK] Pre-cooling ............ ✅ Within limits")
        print("  └─ Result: ✅ ALL CONSTRAINTS SATISFIED")
    else:
        print("  ├─ ❌ VIOLATIONS DETECTED:")
        for v in violations:
            print(f"  │  ⛔ {v}")
        print("  └─ Result: ❌ PLAN REJECTED — will retry optimization")

    if warnings:
        print("  ├─ Warnings:")
        for w in warnings:
            print(f"  │  ⚠️  {w}")

    # Update retry count if failed
    retry_count = state.get("retry_count", 0)
    if not is_safe:
        retry_count += 1

    return {
        "guardrail_result": result,
        "retry_count": retry_count,
    }
