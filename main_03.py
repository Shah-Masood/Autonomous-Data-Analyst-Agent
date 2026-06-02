import sys
from dotenv import load_dotenv
from pathlib import Path
import random

load_dotenv(Path(__file__).parent / ".env")   # ← must be FIRST

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from agent_02 import build_analyst_graph

# ---------------------------------------------------------------------------
# Pretty-printer for streaming output
# ---------------------------------------------------------------------------
 
DIVIDER = "─" * 64
 
def _truncate(text: str, n: int = 200) -> str:
    return text[:n] + "…" if len(text) > n else text
 
 
def stream_and_print(graph, question: str) -> str:
    """
    Stream the graph, printing each step, and return the final answer text.
    """
    print(f"\n{DIVIDER}")
    print(f" ❓ {question}")
    print(f"{DIVIDER}\n")
 
    final_answer = ""
    step         = 0
 
    for event in graph.stream(
        {"messages": [HumanMessage(content=question)]},
        {"recursion_limit": 30},
    ):
        for node_name, node_output in event.items():
            for msg in node_output.get("messages", []):
 
                # --- Agent decided to call a tool ---
                if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                    step += 1
                    for tc in msg.tool_calls:
                        print(f"[Step {step}] 🔧  {tc['name']}")
                        # Print meaningful arg preview
                        args = tc.get("args", {})
                        if "query" in args:
                            print(f"         SQL: {_truncate(args['query'], 120)}")
                        elif "table_name" in args:
                            print(f"         table: {args['table_name']}")
                        elif "title" in args:
                            print(f"         title: {_truncate(args['title'], 80)}")
 
                # --- Tool returned a result ---
                elif isinstance(msg, ToolMessage):
                    content = str(msg.content)
                    print(f"         ↳ {_truncate(content, 120)}\n")
 
                # --- Agent gave a final text answer ---
                elif isinstance(msg, AIMessage):
                    content = msg.content
                    if isinstance(content, list):
                        # Some Claude responses return a list of content blocks
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "text":
                                final_answer += block["text"]
                    elif isinstance(content, str):
                        final_answer = content
 
    print(f"\n{DIVIDER}")
    print("Final Answer\n")
    print(final_answer)
    print(f"{DIVIDER}\n")
 
    return final_answer
 
 
# ---------------------------------------------------------------------------
# Demo questions (change or extend freely)
# ---------------------------------------------------------------------------
 
DEMO_QUESTIONS = [
    "What are the top 5 best-selling products by total revenue? Generate a bar chart.",
 
    "Analyse our customer base: break down revenue by customer tier (bronze/silver/gold). "
    "Which tier is most valuable? Show a pie chart and write a report.",
 
    "What does our monthly revenue trend look like across 2023 and 2024? "
    "Plot a line chart and explain any seasonality or growth patterns.",
 
    "Which product categories have the highest profit margins? "
    "Show a bar chart of margin % per category.",
 
    "Are there any concerning trends in refund rates over time? "
    "Write a detailed report with your findings and recommendations.",
]
 
 
# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
 
def main():
    graph = build_analyst_graph()
 
    # Accept a question from the command line, or fall back to the first demo
    if len(sys.argv) > 1:
        question = " ".join(sys.argv[1:])
    else:
        question = random.choice(DEMO_QUESTIONS)
        print("\nNo question provided — running demo question.")
        print("Tip: python main.py \"your question here\"\n")
 
    stream_and_print(graph, question)
 
 
if __name__ == "__main__":
    main()