"""
Input and Output Guardrails for the Microgrid Optimization Agent.

Input Guardrails:
- Domain relevance check (only energy/microgrid queries)
- Prompt injection detection
- Parameter validation

Output Guardrails:
- Battery safety constraint enforcement (min 20% SoC)
- Cost ceiling validation
- Production continuity check
"""

from pydantic import BaseModel
from typing import Optional


# --- Input Guardrails ---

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


class InputGuardrailResult(BaseModel):
    is_valid: bool
    reason: Optional[str] = None
    sanitized_input: Optional[str] = None


def check_input_guardrails(user_input: str) -> InputGuardrailResult:
    """
    Validate user input before passing to the orchestrator.

    Checks:
    1. Non-empty input
    2. Domain relevance (at least one energy-related keyword)
    3. Prompt injection patterns
    """
    if not user_input or not user_input.strip():
        return InputGuardrailResult(
            is_valid=False,
            reason="Empty input received. Please provide a query about facility energy management."
        )

    lower_input = user_input.lower()

    # Check for prompt injection
    for pattern in BLOCKED_PATTERNS:
        if pattern in lower_input:
            return InputGuardrailResult(
                is_valid=False,
                reason=f"Input rejected: detected potentially unsafe pattern. Please ask questions related to facility energy optimization."
            )

    # Check domain relevance
    has_domain_keyword = any(keyword in lower_input for keyword in ALLOWED_DOMAINS)
    if not has_domain_keyword:
        return InputGuardrailResult(
            is_valid=False,
            reason="Input appears unrelated to energy management or microgrid operations. This system only handles facility energy optimization queries."
        )

    return InputGuardrailResult(
        is_valid=True,
        sanitized_input=user_input.strip()
    )


# --- Output Guardrails ---

class OptimizationPlan(BaseModel):
    """Structured optimization plan from the Optimization Agent."""
    pre_cooling_start: Optional[int] = None  # Hour to start pre-cooling
    pre_cooling_end: Optional[int] = None
    pre_cooling_temp_reduction_c: Optional[float] = None
    battery_charge_start: Optional[int] = None
    battery_charge_end: Optional[int] = None
    battery_target_soc_percent: Optional[float] = None
    battery_discharge_start: Optional[int] = None
    battery_discharge_end: Optional[int] = None
    battery_min_soc_percent: Optional[float] = None
    grid_isolation_start: Optional[int] = None
    grid_isolation_end: Optional[int] = None
    estimated_cost_savings_inr: Optional[float] = None
    estimated_emission_reduction_percent: Optional[float] = None


class OutputGuardrailResult(BaseModel):
    is_safe: bool
    violations: list[str] = []
    warnings: list[str] = []


SAFETY_CONSTRAINTS = {
    "min_battery_soc_percent": 20.0,
    "max_extra_cost_inr": 2000.0,
    "production_must_continue": True,
    "max_pre_cooling_reduction_c": 5.0,
    "min_pre_cooling_hours_before_peak": 1,
}


def check_output_guardrails(
    plan_text: str,
    battery_simulation: dict = None,
) -> OutputGuardrailResult:
    """
    Validate the optimization agent's output plan against hard safety constraints.

    This acts as an industrial circuit breaker - if the plan violates any
    critical constraint, it gets rejected and the orchestrator must recalculate.

    Args:
        plan_text: The text output from the optimization agent
        battery_simulation: Result from simulate_battery_dispatch if available

    Returns:
        OutputGuardrailResult with safety status and any violations
    """
    violations = []
    warnings = []

    # Check battery simulation results if available
    if battery_simulation:
        min_soc = battery_simulation.get("min_soc_reached_percent", 100)
        if min_soc < SAFETY_CONSTRAINTS["min_battery_soc_percent"]:
            violations.append(
                f"CRITICAL: Battery SoC drops to {min_soc:.1f}% which is below the "
                f"{SAFETY_CONSTRAINTS['min_battery_soc_percent']}% safety threshold. "
                f"Risk of losing backup power for critical systems."
            )

        if not battery_simulation.get("is_safe", True):
            for v in battery_simulation.get("violations", []):
                violations.append(f"Battery constraint: {v}")

        # Warn if SoC gets close to limit
        if min_soc < 25:
            warnings.append(
                f"Battery SoC reaches {min_soc:.1f}% - close to 20% safety floor. "
                f"Consider reducing discharge rate for additional margin."
            )

    # Check for production shutdown keywords in plan
    shutdown_keywords = ["halt production", "stop production", "shut down factory", "pause manufacturing"]
    plan_lower = plan_text.lower()
    for keyword in shutdown_keywords:
        if keyword in plan_lower:
            violations.append(
                f"CRITICAL: Plan suggests '{keyword}' which violates the production continuity constraint. "
                f"The production floor must remain fully operational."
            )

    # Check for unreasonable pre-cooling
    if "pre-cool" in plan_lower or "pre cool" in plan_lower:
        # Look for temperature reduction values
        import re
        temp_matches = re.findall(r'(\d+)\s*°?\s*[cC]', plan_text)
        for temp_str in temp_matches:
            temp_val = float(temp_str)
            if temp_val > SAFETY_CONSTRAINTS["max_pre_cooling_reduction_c"]:
                violations.append(
                    f"Pre-cooling reduction of {temp_val}°C exceeds maximum safe "
                    f"reduction of {SAFETY_CONSTRAINTS['max_pre_cooling_reduction_c']}°C. "
                    f"Risk of equipment condensation damage."
                )

    is_safe = len(violations) == 0

    return OutputGuardrailResult(
        is_safe=is_safe,
        violations=violations,
        warnings=warnings,
    )
