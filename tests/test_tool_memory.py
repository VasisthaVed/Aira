import pytest
from aria.tool_memory import ToolMemory

def test_tool_preference(tmp_store):
    tm = ToolMemory(tmp_store)
    
    # Tool memory needs 3 uses to make a recommendation
    for _ in range(3):
        tm.record("web_search", "python docs", True, intent_type="deep_help")
        
    tm.record("code_exec", "run script", False, intent_type="deep_help")
    
    best = tm.get_best_tool_for_intent("deep_help")
    assert best == "web_search"
    
    stats = tm.get_tool_stats()
    assert len(stats) == 2
    web_search_stats = next(s for s in stats if s["tool_name"] == "web_search")
    assert web_search_stats["use_count"] == 3
    assert web_search_stats["useful_count"] == 3
