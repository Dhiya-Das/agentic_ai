# -*- coding: utf-8 -*-
"""
Microgrid Optimization Agent - LangGraph Entry Point

Agentic AI system for Schneider Electric's EcoStruxure platform.
Demonstrates autonomous microgrid decarbonization and cost optimization
using LangGraph with parallel data fetching, ReAct tool-calling agents,
and self-correcting guardrail loops.

Usage:
    python main.py                    # Run with default heatwave scenario prompt
    python main.py "your query here"  # Run with custom query
    python main.py --interactive      # Interactive mode
"""

import sys
import os
import time

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

from src.graph import compile_graph


# Default demo scenario
DEFAULT_PROMPT = (
    "We have a severe heatwave tomorrow from 2 PM to 6 PM. "
    "The production floor must remain fully operational. "
    "Optimize our energy footprint to keep extra costs under ₹2,000 "
    "while minimizing our carbon intensity. "
    "If necessary, we can adjust the battery storage discharge schedule "
    "or pre-cool the facility, but do not drop the battery backup below 20% safety threshold."
)


def print_banner():
    print("""
╔══════════════════════════════════════════════════════════════════════════════╗
║                                                                              ║
║   ⚡  EcoStruxure AI Assistant — Microgrid Optimization Agent  ⚡             ║
║                                                                              ║
║   Framework  : LangGraph Multi-Agent System with Parallel Execution          ║
║   Platform   : Schneider Electric EcoStruxure                                ║
║   Domain     : Industrial Microgrid Decarbonization & Cost Optimization      ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
""")


def run_demo(query: str):
    """Run the full LangGraph pipeline."""
    start_time = time.time()

    print("\n" + "═" * 78)
    print("  🚀 PIPELINE START")
    print("═" * 78)
    print(f"  Query: \"{query}\"")
    print(f"  Time : {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("═" * 78)

    # Compile the graph
    print("\n  ⚙️  Compiling LangGraph workflow...")
    app = compile_graph()
    print("  ✅ Graph compiled successfully\n")

    # Initial state
    initial_state = {
        "user_query": query,
        "input_valid": False,
        "input_rejection_reason": None,
        "intent": None,
        "data_needed": None,
        "city": None,
        "plan_reasoning": None,
        "weather_data": None,
        "tariff_data": None,
        "load_data": None,
        "carbon_data": None,
        "battery_data": None,
        "data_analysis": None,
        "data_context": None,
        "optimization_strategy": None,
        "optimization_strategy_raw": None,
        "battery_simulation": None,
        "messages": [],
        "guardrail_result": None,
        "final_response": None,
        "retry_count": 0,
        "status": "running",
        "error": None,
    }

    # Execute the graph
    print("\n" + "┈" * 78)
    print("  ▶ Invoking LangGraph pipeline...")
    print("┈" * 78)
    result = app.invoke(initial_state)

    elapsed = time.time() - start_time

    # Print final output
    print("\n")
    print("╔" + "═" * 76 + "╗")
    print("║" + "  📋 FINAL ACTION PLAN".ljust(76) + "║")
    print("╚" + "═" * 76 + "╝")

    if result.get("final_response"):
        print(f"\n{result['final_response']}")
    elif result.get("input_rejection_reason"):
        print(f"\n  ❌ Rejected: {result['input_rejection_reason']}")
    elif result.get("error"):
        print(f"\n  ❌ Error: {result['error']}")
    else:
        print("\n  ⚠️ No response generated")

    # Execution summary
    print("\n")
    print("╔" + "═" * 76 + "╗")
    print("║" + "  📊 EXECUTION SUMMARY".ljust(76) + "║")
    print("╚" + "═" * 76 + "╝")
    print(f"  ┌─ Timing")
    print(f"  │  Total execution time : {elapsed:.1f}s")
    print(f"  │  Status               : {result.get('status', 'unknown')}")
    print(f"  └─")

    if result.get("battery_simulation"):
        sim = result["battery_simulation"]
        safe_icon = '✅ Safe' if sim.get('is_safe') else '❌ VIOLATION'
        print(f"  ┌─ Battery Safety")
        print(f"  │  Min SoC reached : {sim.get('min_soc_reached_percent', '?')}%")
        print(f"  │  Verdict         : {safe_icon}")
        print(f"  └─")

    if result.get("guardrail_result"):
        gr = result["guardrail_result"]
        gr_icon = '✅ Passed' if gr.get('is_safe') else '⚠️ Violations'
        print(f"  ┌─ Output Guardrail")
        print(f"  │  Result : {gr_icon}")
        if gr.get('warnings'):
            for w in gr['warnings']:
                print(f"  │  ⚠️  {w}")
        print(f"  └─")

    retry_count = result.get("retry_count", 0)
    if retry_count > 0:
        print(f"  Optimization retries: {retry_count}")

    print()
    return result


def interactive_mode():
    """Run in interactive mode - accept queries from stdin."""
    print_banner()
    print("  Type your energy management query (or 'quit' to exit):")
    print("  Example: \"Optimize energy for tomorrow's heatwave, keep costs under ₹2000\"\n")

    while True:
        try:
            query = input("  🏭 Facility Manager > ").strip()
            if query.lower() in ("quit", "exit", "q"):
                print("\n  Goodbye! 👋")
                break
            if not query:
                continue
            run_demo(query)
            print("\n" + "━" * 78 + "\n")
        except KeyboardInterrupt:
            print("\n\n  Interrupted. Goodbye! 👋")
            break


if __name__ == "__main__":
    if len(sys.argv) > 1:
        if sys.argv[1] == "--interactive":
            interactive_mode()
        else:
            query = " ".join(sys.argv[1:])
            print_banner()
            run_demo(query)
    else:
        print_banner()
        print(f"  Running default demo scenario:")
        print(f"  \"{DEFAULT_PROMPT}\"\n")
        run_demo(DEFAULT_PROMPT)
