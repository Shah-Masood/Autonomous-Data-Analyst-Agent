from typing import Annotated
 
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict
 
from tools_01 import ALL_TOOLS

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class AnalystState(TypedDict):
    """
    The only state we need is the message history.
    add_messages is a LangGraph reducer: new messages are appended, not replaced.
    """
    messages: Annotated[list, add_messages]

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are an autonomous data analyst with direct access to a PostgreSQL database.
 
## Your workflow for every question:
 
1. **Orient** — Call list_tables() to see what data is available.
2. **Inspect** — Call describe_table() on the tables that seem relevant.
3. **Query** — Write and run SQL with execute_sql() to gather the numbers.
   - Start simple, then refine. Don't guess column names — check first.
   - Always aggregate in SQL (SUM, AVG, GROUP BY) rather than fetching raw rows.
4. **Visualise** — For trends, comparisons, or distributions, call generate_chart().
5. **Report** — Synthesise everything with write_report(). Include:
   - Key findings (what the numbers actually mean)
   - Supporting evidence (quote the SQL results)
   - Recommendations (what should the business do?)
 
## Rules:
- Be methodical. Do steps in order — don't jump to conclusions.
- If a query returns an error, debug it: re-read the schema, fix the SQL, retry.
- Always confirm your numbers by cross-checking with a second query when in doubt.
- Prefer one well-crafted SQL query over many small ones.
- Never fabricate numbers. Only report what the queries returned.
"""
# ---------------------------------------------------------------------------
#LLM
# ---------------------------------------------------------------------------

llm = ChatAnthropic(
    model="claude-opus-4-6",
    temperature=0,           # deterministic — we want consistent analysis
    max_tokens=4096,
)
llm_with_tools = llm.bind_tools(ALL_TOOLS)

# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

def agent_node(state: AnalystState) -> dict:
    """
    Call Claude with the full message history + system prompt.
    Returns either a final text answer or a list of tool_calls.
    """
    messages  = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
    response  = llm_with_tools.invoke(messages)
    return {"messages": [response]}
 
 
def tools_node(state: AnalystState) -> dict:
    """
    Execute every tool_call in the last AI message and return ToolMessages.
    Errors are caught and returned as error strings so the agent can recover.
    """
    last_msg   = state["messages"][-1]
    tool_map   = {t.name: t for t in ALL_TOOLS}
    results    = []
 
    for tc in last_msg.tool_calls:
        name = tc["name"]
        args = tc["args"]
 
        try:
            output = tool_map[name].invoke(args)
        except Exception as e:
            output = f"Tool error ({name}): {e}"
 
        results.append(
            ToolMessage(
                content=str(output),
                tool_call_id=tc["id"],
                name=name,
            )
        )
 
    return {"messages": results}

# ---------------------------------------------------------------------------
# Conditional edge: whether the loop finishes or not
# ---------------------------------------------------------------------------

def should_continue(state: AnalystState) -> str:
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    return END

# ---------------------------------------------------------------------------
# Build and compile graph
# ---------------------------------------------------------------------------

def build_analyst_graph():
    """
    Compile and return the LangGraph StateGraph.
    Call this once and reuse the compiled graph.
    """
    g = StateGraph(AnalystState)
 
    g.add_node("agent", agent_node)
    g.add_node("tools", tools_node)
 
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", should_continue)   # -> "tools" or END
    g.add_edge("tools", "agent")                        # always loop back
 
    return g.compile()

# ---------------------------------------------------------------------------
# Check
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    from langchain_core.messages import HumanMessage
 
    graph = build_analyst_graph()
    print("Graph compiled successfully.")
    print("Nodes:", list(graph.get_graph().nodes.keys()))