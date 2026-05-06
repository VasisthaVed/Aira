# ARIA v1.0 — reviewed 2026-04-28
"""
ARIA — Adaptive Reasoning & Intent Architecture
Core CLI Entrypoint
"""

import sys
import io
import json
import click
import threading

# Force UTF-8 for Windows Console
if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from rich.console import Console
from rich.table   import Table
from rich.text    import Text
from rich.prompt  import Prompt
from rich.live    import Live
from rich         import box

from aria.profile_store   import ProfileStore
from aria.memory_manager  import MemoryManager
from aria.input_analyser  import InputAnalyser
from aria.ai_connector    import AIConnector
from aria.alignment_engine import AlignmentEngine
from aria.app              import launch_ui
from aria.config           import Config
from aria.core_engine      import AriaEngine

console = Console()

ARIA_BANNER          = """[bold green]Varuna (ARIA)[/bold green] [dim]— Adaptive Reasoning & Intent Architecture[/dim] [dim]v1.0[/dim]"""
PERSONALITY_STORE_KEY = "personality_scores"
QUIT_WORDS           = {"quit", "exit", "bye", "q", "/quit", "/exit"}


@click.group()
def cli():
    """ARIA — your personal AI that actually gets you."""
    pass


# ── CHAT ──────────────────────────────────────────────────────────────────────

@cli.command()
@click.option("--backend", default=None,
              help="AI backend: gemini_free | ollama | claude | openai | openrouter")
@click.option("--key", default=None, envvar="GEMINI_API_KEY",
              help="API key (or set env var)")
def chat(backend, key):
    """Start a conversation with ARIA."""
    engine = AriaEngine(backend=backend, api_key=key)
    store = engine.store

    console.print()
    console.print(ARIA_BANNER)
    console.print("[dim]Type [bold]quit[/bold] to exit. ARIA learns as you talk.[/dim]")
    console.print()

    while True:
        try:
            user_input = Prompt.ask("[bold cyan]You[/bold cyan]").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]Bye.[/dim]")
            break

        if not user_input:
            continue
        if user_input.lower() in QUIT_WORDS:
            console.print("[dim]Bye.[/dim]")
            break

        # ① Intent Calibration Command
        if user_input.startswith("!intent "):
            correct_intent = user_input.replace("!intent ", "").strip()
            with store.lock:
                last_id = store._conn.execute("SELECT id FROM conversation_history ORDER BY id DESC LIMIT 1").fetchone()
                if last_id:
                    store._conn.execute(
                        "UPDATE conversation_history SET intent_type = ? WHERE id = ?",
                        (correct_intent, last_id["id"])
                    )
                    store._conn.commit()
                    console.print(f"[bold green]  ✦ Intent calibrated to: {correct_intent}[/bold green]")
            continue

        # ② Engine Loop
        full_text = ""
        current_status = ""

        with Live(Text(""), refresh_per_second=15, transient=False) as live:
            for update in engine.process_message(user_input):
                status = update.get("status")

                if status in ["analysing", "context", "thinking", "aligning", "recalibrating", "executing", "escalating"]:
                    current_status = update["message"]
                    live.update(Text.from_markup(f"[dim]  ✦ {current_status}[/dim]"))

                elif status in ["streaming", "streaming_recal"]:
                    full_text = update["full_text"]
                    live.update(Text.from_markup(
                        f"[bold cyan]ARIA[/bold cyan] [dim]>[/dim] {full_text}"
                    ))

                elif status == "tool_result":
                    tool_name = update.get("tool", "tool")
                    output = update.get("output", "")
                    live.stop()
                    console.print(f"[dim cyan]  ✦ [{tool_name}] {output}[/dim cyan]")
                    live.start()

                elif status == "alignment_low":
                    live.stop()
                    mismatch_text = " · ".join(update["mismatches"][:3])
                    console.print(f"[bold yellow]  ⚠ Low alignment ({update['score']}): {mismatch_text}[/bold yellow]")
                    choice = Prompt.ask("[dim]  [S]end anyway / [R]ecalibrate?[/dim]", default="s").strip().lower()
                    if not choice.startswith("r"):
                        break
                    live.start()

                elif status == "complete":
                    stats = update["session_stats"]
                    badge = f" [dim](aligned: {update['alignment_score']} | ⚡ {stats['local']} 🧠 {stats['cloud']})[/dim]"
                    live.update(Text.from_markup(
                        f"[bold cyan]ARIA[/bold cyan] [dim]>[/dim] {update['full_text']}{badge}"
                    ))

        console.print()

    engine.close()


# ── MEMORY ────────────────────────────────────────────────────────────────────

@cli.command()
def memory():
    """Show what ARIA has learned about you."""
    store = ProfileStore()

    console.print()
    console.print(ARIA_BANNER)
    console.print()

    # Extracted facts
    facts = store.get_all_memory_facts()
    if facts:
        ftable = Table(
            title="Extracted Facts",
            box=box.SIMPLE_HEAVY,
            title_style="bold green",
            min_width=60,
        )
        ftable.add_column("What",       style="dim",  width=22)
        ftable.add_column("Value",      style="bold", width=30)
        ftable.add_column("Confidence", style="dim",  width=12)
        for f in facts:
            conf_bar = "●" * int(f["confidence"] * 5) + "○" * (5 - int(f["confidence"] * 5))
            ftable.add_row(f["fact_key"].replace("_", " "), f["fact_value"], conf_bar)
        console.print(ftable)
        console.print()
    else:
        console.print("[dim]No facts extracted yet. Chat more.[/dim]\n")

    # Personality
    raw_scores = store.get_preference(PERSONALITY_STORE_KEY)
    if raw_scores:
        try:
            scores = json.loads(raw_scores)
            console.print("[bold]Personality Profile (OCEAN)[/bold]")
            console.print("[dim]Inferred from your conversation patterns[/dim]\n")
            for trait, val in scores.items():
                bar = "█" * int(val * 10) + "░" * (10 - int(val * 10))
                console.print(f"  {trait:20s} {bar} {val:.2f}")
            console.print()
        except Exception:
            pass
    else:
        console.print("[dim]Personality profile not yet built.[/dim]\n")

    # Behavioural patterns
    mem = MemoryManager(store)
    beh = mem.get_behavioural_context()
    if beh:
        btable = Table(
            title="Behavioural Patterns",
            box=box.SIMPLE_HEAVY,
            title_style="bold green",
            min_width=50,
        )
        btable.add_column("Pattern", style="dim",  width=30)
        btable.add_column("Value",   style="bold")
        labels = {
            "avg_message_length":   "Avg message length (words)",
            "avg_urgency":          "Avg urgency score",
            "question_ratio":       "Question ratio",
            "last_response_length": "Preferred response length",
        }
        for k, label in labels.items():
            if k in beh:
                btable.add_row(label, str(beh[k]))
        console.print(btable)
    console.print()
    store.close()


# ── PROFILE ───────────────────────────────────────────────────────────────────

@cli.command()
def profile():
    """Show your current ARIA profile."""
    store = ProfileStore()
    p     = store.get_profile()
    store.close()

    console.print()
    console.print(ARIA_BANNER)
    console.print()

    table = Table(
        title="Your ARIA Profile",
        box=box.SIMPLE_HEAVY,
        header_style="bold",
        title_style="bold green",
        min_width=50,
    )
    table.add_column("Field", style="dim", width=28)
    table.add_column("Value", style="bold")

    def _row(label, val):
        if val is None or val == [] or val == "":
            table.add_row(label, "[dim]—[/dim]")
        elif isinstance(val, list):
            table.add_row(label, ", ".join(val) if val else "[dim]—[/dim]")
        else:
            table.add_row(label, str(val))

    _row("Name",                p.get("name"))
    _row("Total conversations", p.get("total_conversations"))
    _row("Communication style", p.get("communication_style"))
    _row("Preferred length",    p.get("preferred_response_length"))
    _row("Active hours",        _format_hour(p.get("active_hours")))
    _row("Top topics",          p.get("top_topics"))
    _row("Avg satisfaction",    p.get("avg_satisfaction"))

    console.print(table)
    console.print()


# ── STATS ─────────────────────────────────────────────────────────────────────

@cli.command()
def stats():
    """Show detailed satisfaction stats and learning trajectory."""
    store = ProfileStore()

    console.print()
    console.print(ARIA_BANNER)
    console.print()

    # 1. Satisfaction by Intent
    data = store.get_stats_data()
    intent_stats = data["intent_stats"]

    if intent_stats:
        table = Table(title="Performance by Intent", box=box.SIMPLE_HEAVY, title_style="bold green")
        table.add_column("Intent", style="dim", width=20)
        table.add_column("Avg Satisfaction", style="bold")
        table.add_column("Samples", style="dim")

        for row in intent_stats:
            bar = "■" * int(row["avg_sat"] * 10) + "·" * (10 - int(row["avg_sat"] * 10))
            table.add_row(row["intent_type"], f"{bar} {row['avg_sat']:.2f}", str(row["count"]))

        console.print(table)
        console.print()

    # 2. Alignment Score
    avg_align = data.get("avg_alignment")
    if avg_align:
        console.print(f"[bold]Average Alignment Score:[/bold] [cyan]{avg_align}[/cyan]")
        console.print()

    # 3. Satisfaction Trend (Last 10)
    recent_sat = data["recent_sat"]

    if recent_sat:
        console.print("[bold]Recent Satisfaction Trend (Last 10 Exchanges)[/bold]")
        points = list(reversed(recent_sat))
        bar_chart = []
        for p in points:
            h = int(p * 5)
            bar_chart.append("■" * h + " " * (5 - h))

        # Transpose for vertical visualization
        for i in range(4, -1, -1):
            line = "  " + "  ".join(b[i] for b in bar_chart)
            console.print(line)
        console.print("  " + "──" * len(points))
        console.print()

    store.close()


# ── RESET ─────────────────────────────────────────────────────────────────────

@cli.command()
def reset():
    """Wipe all ARIA data and start fresh."""
    confirm = Prompt.ask(
        "[red]This will delete all ARIA data. Type [bold]yes[/bold] to confirm[/red]"
    )
    if confirm.strip().lower() == "yes":
        store = ProfileStore()
        store.export_intent_labels()  # Keep training data
        store.reset()
        store.close()
        from pathlib import Path
        model_path = Path.home() / ".aria" / "intent_model.pkl"
        if model_path.exists():
            model_path.unlink()
        console.print("[green]✓ All data cleared. Fresh start.[/green]")
    else:
        console.print("[dim]Cancelled.[/dim]")


# ── UI ────────────────────────────────────────────────────────────────────────

@cli.command()
def ui():
    """Launch the ARIA Premium Web Interface (Gradio)."""
    console.print("[bold green]Launching ARIA Web Interface...[/bold green]")
    app, theme, css = launch_ui()
    app.launch(show_error=True, theme=theme, css=css)


# ── MCP SERVER ────────────────────────────────────────────────────────────────

@cli.command()
@click.option("--transport", default="stdio", help="Transport mechanism (stdio or sse)")
def mcp(transport):
    """Start the ARIA MCP Server for integration with Cursor, Claude, etc."""
    try:
        from aria.mcp_server import mcp as mcp_app
        if transport == "stdio":
            mcp_app.run(transport="stdio")
        else:
            console.print(f"[bold green]Starting ARIA MCP Server on SSE...[/bold green]")
            mcp_app.run(transport="sse")
    except ImportError as e:
        console.print(f"[red]Error starting MCP Server: {e}[/red]")
        console.print("[dim]Make sure mcp[cli] is installed.[/dim]")

# ── HELPERS ───────────────────────────────────────────────────────────────────

def _try_retrain_intent(analyser, store):
    try:
        rows = store._conn.execute(
            "SELECT user_input, intent_type FROM conversation_history "
            "WHERE intent_type IS NOT NULL ORDER BY id DESC LIMIT 200"
        ).fetchall()
        data = [dict(r) for r in rows]

        persistent_data = store.import_intent_labels()
        for p in persistent_data:
            data.append({"user_input": p["text"], "intent_type": p["label"]})

        analyser.train_from_history(data)
    except Exception:
        pass


def _format_hour(hour_str):
    if hour_str is None:
        return None
    try:
        h       = int(hour_str)
        suffix  = "AM" if h < 12 else "PM"
        display = h if h <= 12 else h - 12
        if display == 0:
            display = 12
        return f"{display}:00 {suffix}"
    except Exception:
        return hour_str


# ── CONFIG ────────────────────────────────────────────────────────────────────

@cli.group()
def config():
    """Manage ARIA configuration."""
    pass

@config.command("show")
def config_show():
    """Show current configuration."""
    c = Config()
    c.load()
    table = Table(title="ARIA Configuration", box=box.SIMPLE_HEAVY)
    table.add_column("Key", style="bold cyan")
    table.add_column("Value", style="green")
    for k, v in c._config.items():
        table.add_row(k, str(v))
    console.print(table)

@config.command("set")
@click.argument("key")
@click.argument("value")
def config_set(key, value):
    """Set a configuration value. E.g. aria config set backend ollama"""
    c = Config()
    c.load()
    c.set(key, value)
    console.print(f"[green]Set {key} = {value}[/green]")


# ── ENTRY ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    cli()
