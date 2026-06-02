import os
from datetime import datetime

import psycopg2
import psycopg2.extras
import pandas as pd
import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
from langchain_core.tools import tool

# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------

def _db_config() -> dict:
    return {
        "host":     os.getenv("DB_HOST", "localhost"),
        "port":     int(os.getenv("DB_PORT", "5432")),
        "database": os.getenv("DB_NAME", "analyst_demo"),
        "user":     os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", ""),
    }

def _get_conn():
    """Return a fresh psycopg2 connection."""
    return psycopg2.connect(**_db_config())

# ---------------------------------------------------------------------------
# Tool 1 - list_tables
# ---------------------------------------------------------------------------

@tool
def list_tables() -> str:
    """
    List every table in the public schema along with its column count and
    approximate row count. Use this FIRST to orient yourself in a new database.
    """
    sql = """
        SELECT
            t.table_name,
            COUNT(c.column_name)  AS col_count,
            (
                SELECT reltuples::BIGINT
                FROM   pg_class
                WHERE  relname = t.table_name
            ) AS approx_rows
        FROM information_schema.tables  t
        JOIN information_schema.columns c
          ON c.table_name  = t.table_name
         AND c.table_schema = 'public'
        WHERE t.table_schema = 'public'
          AND t.table_type   = 'BASE TABLE'
        GROUP BY t.table_name
        ORDER BY t.table_name;
    """
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                rows = cur.fetchall()
    except Exception as e:
        return f"Error: {e}"
 
    if not rows:
        return "No tables found in the public schema."
 
    lines = ["Tables in database:\n"]
    for name, cols, approx in rows:
        lines.append(f"  • {name}  ({cols} columns, ~{approx:,} rows)")
    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Tool 2 - describe_table
# ---------------------------------------------------------------------------

@tool
def describe_table(table_name: str) -> str:
    """
    Return the full column schema (name, type, nullable, default) plus 3
    sample rows for a given table. Call this before writing queries so you
    know exact column names and types.
    """
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
 
                # Column metadata
                cur.execute(
                    """
                    SELECT column_name, data_type, is_nullable, column_default
                    FROM information_schema.columns
                    WHERE table_name = %s AND table_schema = 'public'
                    ORDER BY ordinal_position;
                    """,
                    (table_name,),
                )
                columns = cur.fetchall()
                if not columns:
                    return f"Table '{table_name}' not found."
 
                # Exact row count
                cur.execute(f'SELECT COUNT(*) FROM "{table_name}"')
                row_count = cur.fetchone()[0]
 
                # Sample rows
                cur.execute(f'SELECT * FROM "{table_name}" LIMIT 3')
                samples   = cur.fetchall()
                col_names = [d[0] for d in cur.description]
 
    except Exception as e:
        return f"Error: {e}"
 
    lines = [f"Table: {table_name}  ({row_count:,} rows)\n", "Columns:"]
    for col, dtype, nullable, default in columns:
        null_str    = "nullable" if nullable == "YES" else "NOT NULL"
        default_str = f"  default={default}" if default else ""
        lines.append(f"  {col:<25} {dtype:<20} {null_str}{default_str}")
 
    lines += ["", "Sample rows (first 3):"]
    header = " | ".join(col_names)
    lines.append("  " + header)
    lines.append("  " + "-" * len(header))
    for row in samples:
        lines.append("  " + " | ".join(str(v) for v in row))
 
    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Tool 3 - execute_sql
# ---------------------------------------------------------------------------

@tool
def execute_sql(query: str) -> str:
    """
    Execute a read-only SQL query (SELECT or WITH … SELECT) and return the
    results as a formatted table.
 
    Rules enforced:
    - Only SELECT / WITH queries are accepted — no INSERT/UPDATE/DELETE/DROP.
    - Results are capped at 200 rows to keep context manageable.
    - For full-dataset aggregations, do them in SQL rather than fetching raw rows.
    """
    stripped = query.strip().upper()
    if not (stripped.startswith("SELECT") or stripped.startswith("WITH")):
        return "Error: Only SELECT / WITH queries are allowed."
 
    LIMIT = 200
    try:
        with _get_conn() as conn:
            capped = f"SELECT * FROM ({query.rstrip(';')}) _q LIMIT {LIMIT}"
            df     = pd.read_sql_query(capped, conn)
    except Exception as e:
        return f"SQL Error: {e}"
 
    if df.empty:
        return "Query returned 0 rows."
 
    result  = f"Returned {len(df)} row(s):\n\n"
    result += df.to_string(index=False, max_rows=50)
 
    if len(df) == LIMIT:
        result += f"\n\nResults capped at {LIMIT} rows — refine the query if needed."
 
    return result

# ---------------------------------------------------------------------------
# Tool 4 - generate_chart
# ---------------------------------------------------------------------------

@tool
def generate_chart(
    query:str,
    chart_type:str,
    title:str,
    x_column:str,
    y_column:str,
    output_filename:str = "",
    ) -> str:
    """
    Run a SQL query and render the results as a chart saved to charts/.
 
    Parameters
    ----------
    query           : SQL SELECT that returns at least x_column and y_column.
    chart_type      : One of: bar | line | scatter | pie | histogram
    title           : Human-readable title shown above the plot.
    x_column        : Column for the x-axis (or pie slice labels).
    y_column        : Column for the y-axis (or pie slice values).
    output_filename : Optional base filename without extension.
                      Auto-generated from timestamp if omitted.
 
    Returns the saved file path on success.
    """
    try:
        with _get_conn() as conn:
            df = pd.read_sql_query(query, conn)
    except Exception as e:
        return f"SQL Error: {e}"
 
    if df.empty:
        return "No data returned — chart not created."
 
    for col in (x_column, y_column):
        if col not in df.columns:
            return f"Column '{col}' not found. Available: {list(df.columns)}"
 
    # ---- plot ----
    fig, ax = plt.subplots(figsize=(12, 6))
    try:
        plt.style.use("seaborn-v0_8-whitegrid")
    except Exception:
        pass   # older matplotlib versions use a different style name
 
    if chart_type == "bar":
        ax.bar(df[x_column].astype(str), df[y_column], color="steelblue", edgecolor="white")
        plt.xticks(rotation=45, ha="right")
 
    elif chart_type == "line":
        ax.plot(df[x_column], df[y_column], marker="o", linewidth=2, color="steelblue")
        plt.xticks(rotation=45, ha="right")
 
    elif chart_type == "scatter":
        ax.scatter(df[x_column], df[y_column], alpha=0.6, color="steelblue")
 
    elif chart_type == "pie":
        ax.pie(
            df[y_column],
            labels=df[x_column].astype(str),
            autopct="%1.1f%%",
            startangle=140,
        )
 
    elif chart_type == "histogram":
        ax.hist(df[y_column], bins=20, color="steelblue", edgecolor="white")
        ax.set_xlabel(y_column)
 
    else:
        plt.close()
        return (
            f"Unknown chart_type '{chart_type}'. "
            "Choose: bar | line | scatter | pie | histogram"
        )
 
    ax.set_title(title, fontsize=14, fontweight="bold", pad=15)
    if chart_type not in ("pie", "histogram"):
        ax.set_xlabel(x_column, labelpad=8)
        ax.set_ylabel(y_column, labelpad=8)
 
    plt.tight_layout()
 
    os.makedirs("charts", exist_ok=True)
    fname    = output_filename or f"chart_{datetime.now().strftime('%H%M%S')}"
    filepath = os.path.join("charts", f"{fname}.png")
    plt.savefig(filepath, dpi=150, bbox_inches="tight")
    plt.close()
 
    return f"Chart saved → {filepath}  ({len(df)} data points)"

# ---------------------------------------------------------------------------
# Tool 5 - write_report
# ---------------------------------------------------------------------------

@tool
def write_report(title: str, content: str, filename: str = "") -> str:
    """
    Persist a structured analysis report as a Markdown file in reports/.
 
    Parameters
    ----------
    title    : Report heading (plain text, not markdown).
    content  : Full report body in Markdown. Include ## sections, tables,
               bullet points, key findings, and recommendations.
    filename : Optional base name without extension. Auto-generated if omitted.
 
    Returns the saved file path.
    """
    os.makedirs("reports", exist_ok=True)
    fname    = filename or f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    filepath = os.path.join("reports", f"{fname}.md")
 
    header = (
        f"# {title}\n\n"
        f"*Generated by Autonomous Data Analyst — "
        f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n\n"
        "---\n\n"
    )
 
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(header + content)
 
    return f"Report saved → {filepath}"

# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

ALL_TOOLS = [list_tables, describe_table, execute_sql, generate_chart, write_report]