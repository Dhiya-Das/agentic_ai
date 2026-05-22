# EcoStruxure AI Assistant — Technical Architecture Guide

## What Is This System?

An **AI-powered energy optimization system** for Schneider Electric's EcoStruxure platform, targeting manufacturing facilities in India.

It autonomously creates hour-by-hour **energy dispatch plans** for industrial microgrids (facilities with rooftop solar + battery storage). Given a scenario (e.g., "heatwave tomorrow, minimize cost and carbon"), it:

1. Fetches real-time data — weather/solar forecasts, grid carbon intensity, time-of-day electricity tariffs, battery state, factory load profiles
2. Analyzes critical windows (peak tariff hours, high-carbon periods, extreme weather)
3. Optimizes a dispatch strategy — when to charge/discharge batteries, pre-cool facilities, shift loads
4. Enforces safety constraints — battery ≥20% SoC, no production halts, cost cap of ₹2,000, pre-cooling ≤5°C

---

## Domain Terminology

### Microgrid
A small, self-contained power system for a building or facility. Instead of relying 100% on the electricity grid, a factory might have:
- **Rooftop solar panels** (generates free electricity during the day)
- **Battery storage** (stores excess solar energy for later use)
- **Grid connection** (buys power from the utility when needed)

The "micro" means it's local to one site — the factory decides when to use solar, when to use the battery, and when to buy from the grid.

### MSEDCL / TANGEDCO
State electricity boards (utilities) in India:
- **MSEDCL** = Maharashtra State Electricity Distribution Company Limited (serves Maharashtra — Mumbai, Pune, etc.)
- **TANGEDCO** = Tamil Nadu Generation and Distribution Corporation (serves Tamil Nadu — Chennai, etc.)

They set **tariff rates** — how much you pay per unit of electricity (₹/kWh), which varies by time of day:
- **Off-peak** (night): cheap (~₹6/kWh)
- **Peak** (afternoon/evening): expensive (~₹10/kWh)

---

## What We Check to Optimize Power Usage

| Factor | What it tells us |
|--------|-----------------|
| Weather & Solar Generation | Hourly temperature forecast, solar irradiance, cloud cover — how much free solar power we'll get |
| Electricity Tariff (Price) | Which hours are cheap vs expensive, peak/off-peak windows |
| Grid Carbon Intensity | What percentage of the grid is running on coal vs renewables at any given time |
| Battery State | Current charge level, capacity, max charge/discharge rates, safety floor |
| Factory Load Profile | Baseline power demand per hour, temperature sensitivity, critical vs shiftable loads |

### The Optimization Decision Matrix (Emergent LLM Behavior)

| Factor | Drives this decision |
|--------|---------------------|
| Solar forecast high + tariff high | Use solar directly, don't buy grid |
| Tariff low (night) + battery not full | Charge battery from grid |
| Tariff high (peak) + battery has charge | Discharge battery, avoid grid |
| Carbon high + battery available | Use battery to avoid dirty grid power |
| Heatwave coming + tariff low now | Pre-cool the building now while power is cheap |
| Solar dropping + peak approaching | Conserve battery for the expensive window |

> **Note:** This matrix is NOT explicitly fed to the LLM. The LLM derives these decisions from the combination of raw data + constraints + strategy levers provided to it.

---

## Graph Type

This is a **Directed Graph with cycles** (NOT a DAG). The retry loop from output guardrail back to optimization agent makes it cyclic. LangGraph supports this.

---

## Step-by-Step Pipeline

### Step 1: Entry Point (`main.py`)

When you run `uv run python main.py "query"`:
1. Loads environment variables from `.env` (OpenAI API key + model name)
2. Calls `compile_graph()` — builds the entire LangGraph workflow
3. Creates an initial state dictionary with all fields set to `None`/defaults
4. Calls `app.invoke(initial_state)` — kicks off graph execution

**Packages:**
- `python-dotenv` — loads secrets from `.env` file
- `sys` — reads command-line arguments
- `time` — measures execution time

The **state dict** is the single object that flows through every node. Each node reads from it and writes back.

---

### Step 2: Graph Compilation (`src/graph.py` + `src/state.py`)

Like drawing a flowchart before running anything.

**`GraphState` (TypedDict):** A dictionary with named fields — like a form passed around and filled in by each step. Fields include: `user_query`, `input_valid`, `intent`, `data_needed`, `weather_data`, `battery_data`, `final_response`, etc.

**`compile_graph()`:** Builds a directed graph of nodes and edges:
1. Registers all nodes (each node = one function)
2. Draws edges (connections between nodes)
3. Adds conditional edges (if/else decision points)

**Packages:**
- `langgraph` — the framework for defining workflows as graphs. Handles node ordering, parallel execution, conditional branching, retries.
- `typing.TypedDict` — defines the shape of the state dictionary
- `langgraph.types.Send` — instruction for "run these nodes at the same time"

**Why a graph?**
- Parallel execution (fetch 4 data sources at once)
- Conditional routing (skip optimization for info queries)
- Retry loops (guardrail rejection → try again)
- Visualization (the `graph.mmd` file)

---

### Step 3: Input Guardrail (`src/nodes/input_guardrail.py`)

The bouncer at the door. Decides if the query is allowed — **without calling any LLM** (instant and free).

**Three checks:**
1. **Empty input?** → reject
2. **Prompt injection?** — scans for patterns like "ignore previous", "forget your instructions", "act as", etc. → reject
3. **Domain relevant?** — at least one keyword from allowed list must appear (energy, battery, solar, tariff, etc.) → reject if none found

**No packages needed** — plain Python string matching. Intentionally rule-based:
- Fast (microseconds)
- Free (no API tokens)
- Deterministic (same input = same result)
- Safe (malicious prompts never reach the LLM)

---

### Step 4: Orchestrator (`src/nodes/orchestrator.py`)

The brain that plans. **First LLM call** in the pipeline.

Sends the user's query to GPT-4o-mini and asks: "Is this an optimization request or informational? What data sources do I need? What city?"

LLM responds with JSON:
```json
{
  "intent": "informational",
  "data_needed": ["battery"],
  "city": "chennai",
  "reasoning": "User asking for battery status"
}
```

**Why this matters:** Without it, the system would always fetch everything. The orchestrator makes it smart about what work to do.

**LLM settings:** `temperature=0.0` (deterministic), `max_tokens=200` (small JSON response)

**Packages:**
- `langchain_core.messages` — `SystemMessage` + `HumanMessage` for the LLM call
- `langchain_openai` (via `src/llm.py`) — wraps OpenAI's API
- `json` — parses LLM's JSON response

---

### Step 5: Parallel Data Fetch (`src/nodes/data_fetch.py`)

Gathers all information needed, launching multiple fetch nodes **simultaneously** using LangGraph's `Send()`.

**The 4 fetch nodes:**

| Node | Source | Network Call? | What it gets |
|------|--------|--------------|-------------|
| `fetch_weather` | MCP Weather Server → Open-Meteo API | Yes (live) | Hourly temps, solar radiation, heatwave detection |
| `fetch_tariff` | Local JSON file | No | Time-of-day pricing slots |
| `fetch_carbon` | MCP Carbon Server → Grid mix model | Yes (live) | Clean/dirty hours based on coal vs renewables |
| `fetch_battery` | Local function (simulated) | No | Current SoC, capacity, rates |

**What is MCP?**
Model Context Protocol — a standard interface for giving AI agents access to external tools/APIs. Each MCP server is a separate Python subprocess communicating over stdio. Lets you swap providers without changing main code.

**After all fetches:** `post_fetch_node` runs — generates factory load profile if needed (depends on weather temperatures).

**Time saved:** Sequential ~5.2s vs parallel ~3s.

**Packages:**
- `mcp` — MCP protocol client
- `langchain-mcp-adapters` — converts MCP tools to LangChain format
- `asyncio` — handles async MCP calls
- `concurrent.futures` — bridges async/sync contexts
- `langgraph.types.Send` — parallel dispatch

---

### Step 6: Routing Decision (`src/graph.py`)

Simple if/else after post_fetch:

```python
if intent == "informational":  → direct_response (short path)
else:                          → data_analyzer (full optimization path)
```

Keeps simple queries fast (~7s) and only runs heavy optimization when needed (~30-40s).

---

### Step 7: Direct Response (informational path, `src/nodes/direct_response.py`)

For queries like "What's our battery status?" — single LLM call that takes fetched data and writes a nice answer. Done. No optimization, no guardrails.

---

### Step 8: Data Analyzer (`src/nodes/data_analyzer.py`)

Takes all raw fetched data and produces a **human-readable analysis** for the optimization agent.

Sends everything to LLM with instruction: "Find critical time windows, opportunities, conflicts, and constraints."

**Example output:** "14:00-18:00 is critical — tariff peak overlaps with heatwave. Battery at 45% with 500 kWh usable. Charge tonight at cheap rate."

**Why not pass raw data directly to optimizer?**
1. Token efficiency — condenses thousands of numbers into what matters
2. Better reasoning — optimizer works better with pre-analyzed insights
3. Separation of concerns — one LLM analyzes, another optimizes

**LLM settings:** `temperature=0.2`, `max_tokens=1500`

---

### Step 9: Optimization Agent (`src/nodes/optimization.py`)

The most powerful node. Uses the **ReAct pattern** — LLM thinks, calls tools, reads results, thinks again, calls more tools — in a loop until done.

**ReAct = Reason + Act:**
```
Think → "I need to check if this schedule is safe"
Act   → calls simulate_battery_dispatch(...)
Observe → "min SoC 18% — VIOLATION"
Think → "Need to reduce discharge at hour 16"
Act   → calls simulate_battery_dispatch(adjusted)
Observe → "min SoC 22% — safe"
→ Output final strategy
```

**Two tools available:**

| Tool | Purpose |
|------|---------|
| `get_battery_state` | "What do I have to work with?" — returns current battery parameters (capacity, SoC, charge/discharge limits) |
| `simulate_battery_dispatch` | "If I do this plan, will it be safe?" — simulates a 24-hour charge/discharge schedule, returns SoC trajectory and violations |

The LLM decides *on its own* which tools to call and how many times.

**Built with:** `create_react_agent(llm, tools, prompt)` from LangGraph — handles the think-act-observe loop automatically.

**Output:** JSON strategy with phases, battery schedule, projected savings, risks.

**LLM settings:** `temperature=0.3`

**Packages:**
- `langgraph.prebuilt.create_react_agent` — creates the ReAct loop
- `langchain_core.messages` — message types (Human, AI, Tool)
- `langchain_core.tools` — `@tool` decorator for function-calling

---

### Step 10: Output Guardrail (`src/nodes/output_guardrail.py`)

Safety inspector — verifies the strategy won't break anything. **Rule-based, no LLM.**

**4 checks:**
1. **Battery SoC ≥ 20%** — uses simulation result to verify
2. **Production never stops** — scans strategy text for shutdown keywords
3. **Pre-cooling ≤ 5°C** — checks temperature numbers in strategy
4. **Cost ≤ ₹2,000** — verifies projected extra cost

**If violations found:** Increments retry counter and routes back to optimization agent with violation feedback. Max 2 retries.

**Why rule-based?** Safety checks must be deterministic, not hallucination-prone, fast, and auditable.

**Packages:** `re` (regex for extracting temperature numbers)

---

### Step 11: Response Generator (`src/nodes/response_generator.py`)

Final step. Turns raw JSON strategy into a **readable action plan** for the facility manager.

Takes strategy JSON + simulation results + guardrail status and formats:
```
## ⚡ Optimized Energy Action Plan
### Action Steps:
1. 22:00-06:00 — Night Charging (₹6.44/kWh)
2. 11:00-14:00 — Pre-Cooling (using solar)
3. 14:00-18:00 — Peak Discharge (avoid ₹9.66/kWh)
### Projected Impact: ₹1,850 saved, 120 kg CO₂ reduced
### Guardrail Verification: All ✅
```

**LLM settings:** `temperature=0.3`, `max_tokens=2000`

---

## Complete Flow Diagram

```
Query → Input Guardrail → Orchestrator → Parallel Fetch → Routing
  → [Informational] → Direct Response → END
  → [Optimization]  → Data Analyzer → Optimization Agent (ReAct) → Output Guardrail
                           ↑                                              │
                           └───────── retry if unsafe (max 2) ────────────┘
                                                                          │
                                                         Response Generator → END
```

---

## Package Summary

| Package | Role |
|---------|------|
| `langgraph` | Workflow orchestration — graph definition, parallel execution, conditional routing, retry loops |
| `langchain-core` | Message types, tool decorators, base abstractions |
| `langchain-openai` | OpenAI GPT-4o-mini integration |
| `mcp` | MCP server SDK (includes FastMCP for building servers) + client for connecting to them |
| `langchain-mcp-adapters` | Bridges MCP tools → LangChain tool format |
| `python-dotenv` | Loads `.env` secrets |
| `requests` | HTTP calls to Open-Meteo API |
| `pydantic` | Data validation (used by LangChain internally) |

---

## Running

```bash
uv run python main.py "What's our battery status?"          # informational
uv run python main.py "Optimize for tomorrow's heatwave"   # full optimization
uv run python main.py --interactive                         # chat mode
```
