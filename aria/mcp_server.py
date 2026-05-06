# ARIA v1.0 — reviewed 2026-04-28
"""
ARIA — MCP Server (Model Context Protocol)
Exposes ARIA's intelligence (profile, memory, intent analysis) as tools and resources
that any AI client (Cursor, Claude Desktop, Windsurf) can connect to.
"""

import json
from typing import Dict, Any

from mcp.server.fastmcp import FastMCP

from aria.profile_store import ProfileStore
from aria.memory_manager import MemoryManager
from aria.input_analyser import InputAnalyser
from aria.prompt_builder import PromptBuilder

# Initialize the FastMCP server
mcp = FastMCP("ARIA Intelligence Layer")

# Lazy-loaded singletons to avoid connection/thread leaks on import
_store_instance = None
_memory_instance = None

def get_store():
    global _store_instance
    if _store_instance is None:
        _store_instance = ProfileStore()
    return _store_instance

def get_memory():
    global _memory_instance
    if _memory_instance is None:
        _memory_instance = MemoryManager(get_store())
    return _memory_instance

# ── RESOURCES (Read-Only Context) ─────────────────────────────────────────────

@mcp.resource("aria://profile")
def get_user_profile() -> str:
    """
    Returns the user's ARIA profile including their communication style, 
    preferred length, active hours, and personality traits.
    Use this to calibrate your responses to the user's exact preferences.
    """
    store = get_store()
    profile = store.get_profile()
    
    # Try to include personality if available
    raw_personality = store.get_preference("personality_scores")
    if raw_personality:
        try:
            profile["personality_ocean_scores"] = json.loads(raw_personality)
        except Exception:
            pass
            
    return json.dumps(profile, indent=2)

@mcp.resource("aria://memory/facts")
def get_user_facts() -> str:
    """
    Returns all extracted facts and semantic memories ARIA knows about the user.
    Includes work, interests, project context, and locations.
    Use this to avoid asking the user things they've already told you.
    """
    facts = get_store().get_all_memory_facts()
    return json.dumps(facts, indent=2)

@mcp.resource("aria://memory/patterns")
def get_behavioural_patterns() -> str:
    """
    Returns the user's communication patterns (e.g. average urgency, message length).
    """
    patterns = get_memory().get_behavioural_context()
    return json.dumps(patterns, indent=2)


# ── TOOLS (Executable Actions) ────────────────────────────────────────────────

@mcp.tool()
def analyse_input(text: str) -> Dict[str, Any]:
    """
    Run ARIA's core analysis on a block of text.
    Returns detected intent, tone, urgency, and context topics.
    """
    analyser = InputAnalyser()
    result = analyser.analyse(text)
    return {
        "intent_type": result.intent_type,
        "tone": result.tone,
        "urgency": result.urgency,
        "context_topics": result.context_topics
    }

@mcp.tool()
def build_calibrated_prompt(task_description: str) -> str:
    """
    Pass a task description to receive an optimized system prompt that instructs
    you exactly how to respond to the user based on their ARIA personality profile.
    """
    analyser = InputAnalyser()
    builder = PromptBuilder()
    
    analysis = analyser.analyse(task_description)
    store = get_store()
    profile = store.get_profile()
    
    raw_personality = store.get_preference("personality_scores")
    personality = json.loads(raw_personality) if raw_personality else {}
    
    pkg = builder.build(
        user_input=task_description,
        analysis=analysis,
        profile=profile,
        recent_context=[],
        personality_scores=personality,
        extracted_facts=[],
        behavioural_context={}
    )
    
    return pkg["system"]

@mcp.tool()
def add_memory(text: str) -> str:
    """
    Save a new fact or interaction to ARIA's permanent semantic memory (Mem0).
    Use this when the user tells you something important about themselves or the project.
    """
    get_memory().extract_facts_llm(text, "Acknowledged.")
    return "Synced to semantic memory."

@mcp.tool()
def search_memory(query: str) -> str:
    """
    Search ARIA's semantic memory for specific facts about the user.
    """
    results = get_memory().get_relevant_facts(query)
    
    if not results:
        return "No relevant memories found."
    return json.dumps([r["value"] for r in results], indent=2)

if __name__ == "__main__":
    # Start the server using stdio transport
    mcp.run()
