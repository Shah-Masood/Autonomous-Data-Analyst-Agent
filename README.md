# Autonomous Data Analyst Agent

A fully autonomous data analyst powered by **Claude + LangGraph + PostgreSQL**. Given a plain-English question like *"Which product categories have the highest profit margins?"* or *"Show me monthly revenue trends and flag anything unusual"*, the agent independently explores the database schema, writes and executes SQL, generates charts, and synthesises findings into a structured report — with no human in the loop between the question and the answer.

---

## Architecture

```
                         ┌─────────────────────────────┐
                         │       setupDB_00.py          │
                         │  (one-time DB seed script)   │
                         └──────────────┬──────────────┘
                                        │ creates & populates
                                        ▼
                              ┌─────────────────┐
                              │   PostgreSQL     │
                              │  analyst_demo    │
                              │                  │
                              │  • customers     │
                              │  • products      │
                              │  • orders        │
                              │  • order_items   │
                              └────────┬────────┘
                                       │
                    ┌──────────────────┼──────────────────┐
                    ▼                                     ▼
             tools_01.py                           agent_02.py
          (5 LangChain @tools)               (LangGraph ReAct loop)
                                                          │
          • list_tables                    ┌──────────────┤
          • describe_table                 ▼              ▼
          • execute_sql            agent_node        tools_node
          • generate_chart         (Claude LLM)   (tool executor)
          • write_report                 │              │
                                         └──────┬───────┘
                                                │ loops until done
                                                ▼
                              ┌─────────────────────────────┐
                              │         main_03.py          │
                              │    (CLI — streams steps)    │
                              └─────────────────────────────┘
                                                │
                              ┌─────────────────────────────┐
                              │          app_04.py          │
                              │  (Streamlit UI — expanders, │
                              │   inline charts, report)    │
                              └─────────────────────────────┘
```

### Agent loop (LangGraph ReAct)

```
START
  │
  ▼
agent_node  ──── Claude decides: call a tool, or answer?
  │
  ├── tool_calls present? ──YES──► tools_node ──► back to agent_node
  │
  └── no tool_calls? ──────────► END  (final answer returned)
```

Every pass through `tools_node` executes all tool calls from the last AI message, wraps each result in a `ToolMessage`, and returns them to the agent for the next reasoning step. The loop runs until Claude produces a message with no further tool calls.

---

## Quickstart

### Requirements

- Python 3.10+
- PostgreSQL 14+ (local install — service must be running)
- An [Anthropic API key](https://console.anthropic.com)

### Install

```bash
pip install -r requirements.txt
```

`requirements.txt`:
```
langgraph>=0.2.0
langchain-core>=0.3.0
langchain-anthropic>=0.3.0
psycopg2-binary>=2.9.0
pandas>=2.0.0
matplotlib>=3.7.0
python-dotenv>=1.0.0
streamlit
```

### Configure `.env`

Create a `.env` file in the project root:

```
ANTHROPIC_API_KEY=sk-ant-api03-...

DB_HOST=localhost
DB_PORT=5432
DB_NAME=analyst_demo
DB_USER=postgres
DB_PASSWORD=your_postgres_password
```

### Run the full pipeline

```bash
# Phase 1 — create and seed the database (run once)
python setupDB_00.py

# Phase 4 — ask a question via CLI
python main_03.py "Which product category is most profitable?"

# Phase 5 — launch the web UI
python -m streamlit run app_04.py
```

---

## Phase-by-phase details

### Phase 1 — Database setup (`setupDB_00.py`)

One-time script that creates the `analyst_demo` PostgreSQL database and seeds it with realistic e-commerce data.

**Schema:**

| Table | Rows | Description |
|---|---|---|
| `customers` | 200 | id, name, email, city, country, signup_date, tier |
| `products` | 15 | id, name, category, price, cost, stock |
| `orders` | 1,000 | id, customer_id, order_date, status, shipping_city |
| `order_items` | ~2,500 | id, order_id, product_id, quantity, unit_price |

**Data characteristics:**
- 15 cities across 9 countries (New York, London, Tokyo, Dubai, etc.)
- 5 product categories: Electronics, Furniture, Stationery, Kitchen, Accessories
- Price points from $9.99 (Pen Pack) to $1,299.99 (Laptop Pro 15)
- Order statuses weighted 70% completed / 20% refunded / 10% pending — realistic enough for refund-rate analysis
- Customer tiers weighted 60% bronze / 30% silver / 10% gold
- `random.seed(42)` throughout — fully reproducible

Re-running the script is safe: it `DROP TABLE IF EXISTS ... CASCADE` before recreating, so it resets cleanly.

### Phase 2 — Agent tools (`tools_01.py`)

Five LangChain `@tool`-decorated functions that form the agent's complete toolkit. Each tool is typed and docstring-described so LangGraph can automatically serialise the function signatures into Claude's tool schema.

**`list_tables() → str`**
Queries `information_schema` for all public-schema tables with column count and approximate row count. The agent calls this first on every new question to orient itself before touching any data.

**`describe_table(table_name: str) → str`**
Returns the full column schema (name, data type, nullable, default) plus 3 sample rows. The agent calls this before writing any SQL to verify exact column names and types — avoiding the guessing that causes most SQL errors.

**`execute_sql(query: str) → str`**
Executes any `SELECT` or `WITH … SELECT` query and returns results as a formatted table via `pandas.to_string()`. Safety enforced at two levels:
- Lexical check: rejects anything not starting with `SELECT` or `WITH`
- Row cap: results are hard-limited to 200 rows via a wrapping subquery — the agent is instructed to aggregate in SQL, not in Python

**`generate_chart(query, chart_type, title, x_column, y_column, output_filename) → str`**
Runs a SQL query, loads results into pandas, and renders a matplotlib figure. Supported chart types: `bar`, `line`, `scatter`, `pie`, `histogram`. Saves to `charts/<filename>.png` and returns the file path, which the Streamlit UI intercepts to render inline. Uses `matplotlib.use("Agg")` for headless operation (no display required).

**`write_report(title, content, filename) → str`**
Persists a structured markdown report to `reports/<filename>.md` with an auto-generated header (title + timestamp). The agent is prompted to include key findings, supporting evidence, and recommendations. Returns the file path, which the Streamlit UI intercepts to render as formatted markdown.

### Phase 3 — LangGraph agent (`agent_02.py`)

**State.** The entire agent state is a single field: `messages: Annotated[list, add_messages]`. The `add_messages` LangGraph reducer appends new messages rather than replacing the list, giving the agent full conversation context across every loop iteration.

**`agent_node`.** Prepends the system prompt to the message history and calls `ChatAnthropic` with all five tools bound via `.bind_tools(ALL_TOOLS)`. Returns either an `AIMessage` with `tool_calls` (more work to do) or a plain `AIMessage` with text (done).

**`tools_node`.** Iterates over every `tool_call` in the last AI message, dispatches to the correct tool via a name→function map, wraps each result in a `ToolMessage`, and returns them all. Errors are caught per-call and returned as error strings so the agent can read the error, self-correct, and retry rather than crashing the whole loop.

**`should_continue`.** Conditional edge function that reads the last message: if it has `tool_calls`, route to `tools_node`; otherwise return `END`. This is the entire loop control.

**System prompt design.** The prompt enforces a strict five-step workflow: Orient → Inspect → Query → Visualise → Report. Key rules: never guess column names (always call `describe_table` first), always aggregate in SQL, cross-check numbers with a second query when in doubt, never fabricate data. Setting `temperature=0` makes the agent's reasoning deterministic and consistent.

### Phase 4 — CLI runner (`main_03.py`)

Streams the agent graph and pretty-prints each step as it happens:

```
[Step 1] 🔧  list_tables
         ↳ Tables in database: customers, products, orders, order_items ...

[Step 2] 🔧  describe_table
         table: order_items
         ↳ Table: order_items  (2,480 rows) ...

[Step 3] 🔧  execute_sql
         SQL: SELECT p.category, ROUND(...) AS margin_pct FROM ...
         ↳ Returned 5 row(s): ...
```

Accepts a question as a CLI argument (`python main_03.py "your question"`) or falls back to a randomly chosen demo question. The `recursion_limit: 30` cap prevents runaway loops while leaving enough headroom for complex multi-step analyses.

**Critical implementation note — import order.** `load_dotenv()` must be called *before* importing `agent_02`, because `agent_02` instantiates `ChatAnthropic` at module load time. If `dotenv` runs after the import, `ANTHROPIC_API_KEY` isn't in the environment when the client is constructed, and every API call fails with an auth error even though the key is present in `.env`.

```python
# Correct order
from dotenv import load_dotenv
from pathlib import Path
load_dotenv(Path(__file__).parent / ".env")   # key loaded first

from agent_02 import build_analyst_graph       # ChatAnthropic constructed here
```

### Phase 5 — Streamlit UI (`app_04.py`)

**`@st.cache_resource` on the graph.** `build_analyst_graph()` compiles the LangGraph `StateGraph` and binds tools to the LLM. This is done once per server process and reused across all user interactions. Without caching, each button click would rebuild the graph and re-instantiate the LLM client.

**Random question button.** Uses a `pending_question` staging variable in `st.session_state` rather than the widget's own key. Streamlit forbids writing to a session state key that's already bound to a rendered widget — the staging variable sidesteps this by seeding the `value=` parameter on the next rerun instead.

```python
# Correct pattern for pre-filling a text_input from a button
if st.button("🎲 Random"):
    st.session_state["pending_question"] = random.choice(DEMO_QUESTIONS)
    st.rerun()

question = st.text_input("...", value=st.session_state["pending_question"])
```

**Expander-per-step streaming.** For each tool call, an `st.expander` is created showing the tool's inputs (SQL, table name, chart title, etc.). An `st.empty()` placeholder is stored inside the expander keyed to the tool call's ID. When the corresponding `ToolMessage` arrives in the next stream event, the placeholder is filled with the result — the expander appears to "complete" itself in real time.

**Inline chart rendering.** When a tool result contains `"Chart saved →"`, the file path is parsed from the result string and passed to `st.image()` via a second `st.empty()` placeholder pre-created inside the same expander. Charts render inline at the moment the tool finishes, without the user needing to open a file.

**File-diff approach for reports and charts.** The app snapshots `glob("charts/*.png")` and `glob("reports/*.md")` before the run, then diffs after. Only newly created files are displayed, preventing previously generated artifacts from re-appearing on every rerun.

---

## Design decisions worth defending

| Decision | Why |
|---|---|
| LangGraph over raw `while` loop | Graph-based control flow makes the loop structure explicit and inspectable. Adding memory, parallel tool calls, or human-in-the-loop checkpoints is a config change, not a rewrite. |
| LangGraph over LangChain `AgentExecutor` | `AgentExecutor` is deprecated and hides the loop. LangGraph gives full visibility into state at every node. |
| Five focused tools over one mega-tool | Single-responsibility tools compose cleanly. The agent can call `describe_table` and `execute_sql` independently rather than coupling schema-inspection to query execution. |
| `SELECT`/`WITH`-only safety guard in `execute_sql` | Prevents the agent from accidentally (or adversarially) running `DROP`, `DELETE`, or `UPDATE`. Read-only enforcement belongs in the tool, not in the prompt. |
| `matplotlib.use("Agg")` | The default matplotlib backend tries to open a GUI window. `Agg` (Anti-Grain Geometry) renders to a buffer and saves to file without any display, which is required both for headless CLI runs and Streamlit server deployments. |
| `random.seed(42)` in `setupDB_00.py` | Reproducible data means the same queries return the same numbers every time, making it easy to verify correctness and debug issues. |
| `@st.cache_resource` for the graph | The LLM client and compiled graph are expensive to construct. Caching them at the process level means question 2 starts instantly rather than waiting for re-initialisation. |
| `load_dotenv` before agent import | `ChatAnthropic` reads `ANTHROPIC_API_KEY` at instantiation time (module load), not at call time. Importing the agent before loading `.env` silently produces an auth-less client. |
| `st.empty()` placeholders inside expanders | Allows async-style UI: create the expander shell when the tool call is seen, fill in the result when it arrives — without Streamlit re-rendering the whole page. |
| Row cap via wrapping subquery in `execute_sql` | `LIMIT` appended to the end of a query fails on queries that already have a `LIMIT`. Wrapping in `SELECT * FROM (...) _q LIMIT n` is safe regardless of what the agent wrote. |

---

## Known limitations

1. **pandas SQLAlchemy warning.** `pd.read_sql_query` with a raw `psycopg2` connection triggers a deprecation warning. The connection works correctly — pandas just prefers a SQLAlchemy engine. Replacing `_get_conn()` with a SQLAlchemy `create_engine()` call eliminates the warning with no other changes required.

2. **Stateless per question.** The agent has no memory between questions. Each run starts from an empty message list. Multi-turn conversations like *"Now break that down by city"* (referring to the previous answer) are not supported.

3. **Local filesystem for charts and reports.** Generated PNGs and markdown files accumulate in `charts/` and `reports/` directories on the machine running the server. There is no cleanup, versioning, or cloud storage — not suitable for multi-user deployments without modification.

4. **No Streamlit authentication.** The app runs open with no login. Anyone who can reach the port can run arbitrary (read-only) SQL against the database via the agent.

5. **Single database, single schema.** The tools are hardcoded to the `public` schema of whatever database `DB_NAME` points to. Multi-database or multi-schema support would require passing connection parameters through the agent's state.

6. **`recursion_limit: 30` is a hard ceiling.** Very complex multi-step questions that require many tool calls could hit the limit and return a partial answer. The limit exists to prevent infinite loops, but it's a blunt instrument.

---

## Roadmap (v2 priorities)

- **SQLAlchemy connection layer** — swap psycopg2 direct connection for a SQLAlchemy engine to eliminate the pandas warning and enable connection pooling.
- **Conversation memory** — persist message history in `st.session_state` so follow-up questions carry context from the previous answer.
- **LangSmith tracing** — instrument the graph with LangSmith for per-step latency, token counts, and tool call inspection. One env var away from working with LangGraph.
- **Multi-database support** — expose a database selector in the Streamlit sidebar and pass the chosen connection config through agent state.
- **Chart interactivity** — replace matplotlib PNGs with Plotly figures rendered via `st.plotly_chart()` for hover tooltips, zoom, and pan.
- **Async streaming** — use LangGraph's async API with Streamlit's `async` support to unblock the server thread during long-running queries.
- **Report download button** — `st.download_button` on the generated markdown so users can save the report directly from the UI without navigating the filesystem.
- **Prompt caching** — the system prompt is identical on every call; Anthropic's prompt caching would cut per-question costs by ~40%.

---

## Tech stack

| Layer | Tools |
|---|---|
| LLM | `anthropic` SDK, Claude Opus via `langchain-anthropic` |
| Agent framework | `langgraph` (StateGraph, ReAct loop) |
| Tool definitions | `langchain-core` (`@tool` decorator, `ToolMessage`) |
| Database | PostgreSQL 14+, `psycopg2-binary` |
| Data processing | `pandas` |
| Visualisation | `matplotlib` (Agg backend) |
| UI | `streamlit` |
| Configuration | `python-dotenv` |

---

## Project layout

```
.
├── setupDB_00.py       # Phase 1 — create + seed PostgreSQL database (run once)
├── tools_01.py         # Phase 2 — five LangChain @tool functions
├── agent_02.py         # Phase 3 — LangGraph ReAct agent (nodes, edges, graph)
├── main_03.py          # Phase 4 — CLI runner with streaming step output
├── app_04.py           # Phase 5 — Streamlit web UI
├── requirements.txt
├── .env                # API key + DB credentials (gitignore this)
├── charts/             # Generated chart PNGs (auto-created on first run)
└── reports/            # Generated markdown reports (auto-created on first run)
```

---

## Acknowledgments

- Anthropic for Claude and the tool use API that makes the agent loop possible.
- The LangGraph team for a framework that makes the ReAct loop explicit, inspectable, and extensible.
- PostgreSQL for being PostgreSQL.

---

## License

MIT.
