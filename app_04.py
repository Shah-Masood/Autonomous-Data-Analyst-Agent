import glob
import random
from pathlib import Path
 
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")   # must be before agent import
 
import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
 
from agent_02 import build_analyst_graph
 
# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
 
st.set_page_config(
    page_title="Autonomous Data Analyst",
    page_icon="🤖",
    layout="wide",
)
 
# ---------------------------------------------------------------------------
# Demo questions
# ---------------------------------------------------------------------------
 
DEMO_QUESTIONS = [
    "What are the top 5 best-selling products by total revenue? Generate a bar chart.",
    "Which product categories have the highest profit margins? Show a bar chart and write a report.",
    "Analyse our customer base: break down revenue by tier (bronze/silver/gold). Show a pie chart.",
    "What does our monthly revenue trend look like across 2023 and 2024? Plot a line chart.",
    "Are there any concerning trends in refund rates over time? Write a detailed report.",
    "Which cities generate the most revenue? Show a bar chart.",
]
 
# ---------------------------------------------------------------------------
# Cached graph — built once, reused across reruns
# ---------------------------------------------------------------------------
 
@st.cache_resource
def get_graph():
    return build_analyst_graph()
 
# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
 
st.title("Autonomous Data Analyst")
st.caption("Claude · LangGraph · PostgreSQL")
st.divider()
 
# Question input — keyed so Random button can pre-fill it
if "pending_question" not in st.session_state:
    st.session_state["pending_question"] = ""

question = st.text_input(
    "Ask anything about your data:",
    placeholder="Which product category is most profitable?",
    value=st.session_state["pending_question"],   # seed the value, but don't bind with key=
)
 
col_run, col_rand, _ = st.columns([1, 1, 4])

with col_run:
    run = st.button("▶ Run", type="primary", use_container_width=True)

with col_rand:
    if st.button("Random", use_container_width=True):
        st.session_state["pending_question"] = random.choice(DEMO_QUESTIONS)
        st.rerun()
 
# ---------------------------------------------------------------------------
# Agent run
# ---------------------------------------------------------------------------
 
if run and question.strip():
    graph = get_graph()
 
    # Snapshot existing output files so we can detect new ones after the run
    pre_charts  = set(glob.glob("charts/*.png"))
    pre_reports = set(glob.glob("reports/*.md"))
 
    st.divider()
    st.subheader("Agent steps")
 
    step             = 0
    result_slots     = {}
    image_slots      = {}
    final_answer     = ""
 
    # --- stream ---
    for event in graph.stream(
        {"messages": [HumanMessage(content=question.strip())]},
        {"recursion_limit": 30},
    ):
        for node_name, node_output in event.items():
            for msg in node_output.get("messages", []):
 
                # ── Agent decided to call tool(s) ──────────────────────────
                if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                    for tc in msg.tool_calls:
                        step += 1
                        args = tc.get("args", {})
 
                        # Human-readable expander label
                        labels = {
                            "list_tables":    "List tables",
                            "describe_table": f"Describe table — `{args.get('table_name', '')}`",
                            "execute_sql":    "Execute SQL",
                            "generate_chart": f"Generate chart — {args.get('title', '')}",
                            "write_report":   f"Write report — {args.get('title', '')}",
                        }
                        label = f"Step {step} · {labels.get(tc['name'], tc['name'])}"
 
                        with st.expander(label, expanded=True):
                            # Show the inputs
                            if "query" in args:
                                st.code(args["query"], language="sql")
                            elif "table_name" in args:
                                st.markdown(f"**Table:** `{args['table_name']}`")
                            elif "content" in args:
                                st.markdown(f"**Title:** {args.get('title', '')}")
                            elif not args:
                                st.markdown("*(no arguments)*")
 
                            # Placeholder — filled in when the tool result arrives
                            result_slots[tc["id"]] = st.empty()
                            image_slots[tc["id"]]  = st.empty()
 
                # ── Tool returned a result ─────────────────────────────────
                elif isinstance(msg, ToolMessage):
                    slot = result_slots.get(msg.tool_call_id)
                    if slot:
                        content = str(msg.content)
                        if "Error" in content or "error" in content:
                            slot.error(content[:400])
                        elif content.startswith("Chart saved") or content.startswith("Report saved"):
                            slot.success(content)
                        else:
                            # Truncate very long SQL results for readability
                            display = content if len(content) < 800 else content[:800] + "\n…(truncated)"
                            slot.code(display)
                        if "Chart saved" in content:
                            slot.success(content)
                            # extract the path and render the image right inside the expander
                            chart_path = content.split("→")[1].strip().split("(")[0].strip()
                            image_slots[msg.tool_call_id].image(chart_path, use_container_width=True)
                        elif "Report saved" in content:
                            slot.success(content)
                        elif "Error" in content or "error" in content:
                            slot.error(content[:400])
                        else:
                            display = content if len(content) < 800 else content[:800] + "\n…(truncated)"
                            slot.code(display)
 
                # ── Agent gave a final text answer ─────────────────────────
                elif isinstance(msg, AIMessage):
                    content = msg.content
                    if isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "text":
                                final_answer += block["text"]
                    elif isinstance(content, str):
                        final_answer = content
 
    # --- Final answer ---
    if final_answer:
        st.divider()
        st.subheader("Analysis")
        st.markdown(final_answer)
 
    # --- New charts ---
    new_charts = sorted(set(glob.glob("charts/*.png")) - pre_charts)
    if new_charts:
        st.divider()
        st.subheader("Charts")
        cols = st.columns(min(len(new_charts), 2))
        for i, path in enumerate(new_charts):
            with cols[i % 2]:
                st.image(path, use_container_width=True)
 
    # --- New reports ---
    new_reports = sorted(set(glob.glob("reports/*.md")) - pre_reports)
    if new_reports:
        st.divider()
        st.subheader("Report")
        for path in new_reports:
            with open(path, encoding="utf-8") as f:
                st.markdown(f.read())
 
elif run and not question.strip():
    st.warning("Type a question first!")