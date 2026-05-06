"""
ARIA v1.0 — Integration / Smoke Test Suite
Tests every layer of the stack without a live API key.

Run:
    python -m pytest tests/test_integration.py -v -s
"""

import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# ── Mock AI so no API key is needed ──────────────────────────────────────────

MOCK_RESPONSES = {
    "alignment": json.dumps({"intent_match": 0.85, "tone_match": 0.80}),
    "memory":    json.dumps([
        {"category": "work", "entity": "project",
         "fact": "user is building an AI assistant called ARIA"}
    ]),
    "session": json.dumps({
        "decisions": "Discussed ARIA architecture",
        "new_user_facts": ["Building ARIA, an AI middleware"],
        "goal_progress": {},
        "preferences_noted": None
    }),
    "default": "Here is a clear and direct answer to your question.",
}

def fake_send(pkg):
    system = pkg.get("system", "")
    if "intent_match" in system or "Score AI" in system:
        return MOCK_RESPONSES["alignment"], {"tokens": 20}
    if "Memory Engine" in system:
        return MOCK_RESPONSES["memory"], {"tokens": 30}
    if "Session Recorder" in system:
        return MOCK_RESPONSES["session"], {"tokens": 25}
    return MOCK_RESPONSES["default"], {"tokens": 40}

def fake_send_stream(pkg):
    text, stats = fake_send(pkg)
    for word in text.split():
        yield word + " "
    yield stats


# ── Temp DB fixture — never touches ~/.aria ───────────────────────────────────

import aria.profile_store as ps_module

@pytest.fixture()
def tmp_store(tmp_path):
    """Redirect ProfileStore to a temp directory for the duration of a test."""
    original_dir  = ps_module.ARIA_DIR
    original_path = ps_module.DB_PATH
    ps_module.ARIA_DIR = tmp_path
    ps_module.DB_PATH  = tmp_path / "profile.db"
    yield tmp_path
    ps_module.ARIA_DIR = original_dir
    ps_module.DB_PATH  = original_path


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 1 — InputAnalyser
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,exp_intent,exp_len", [
    ("What is Python?",               "quick_answer", "very_short"),
    ("Write me a sorting algorithm",   "task",         "medium"),
    ("Explain how neural nets work",   "deep_help",    "long"),
    ("I just love coding",             "ideas",        "short"),
])
def test_input_analyser(text, exp_intent, exp_len):
    from aria.input_analyser import InputAnalyser
    r = InputAnalyser().analyse(text)
    assert r.intent_type == exp_intent, f"intent: got={r.intent_type} exp={exp_intent}"
    assert r.response_length_target == exp_len, f"len: got={r.response_length_target} exp={exp_len}"


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 2 — ModelRouter
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,exp_tier", [
    ("What time is it?",                        "local"),
    ("Implement a concurrent B-tree in Python", "cloud_expert"),
    ("Give me some ideas for my weekend",       "cloud_fast"),
])
def test_model_router(text, exp_tier):
    from aria.model_router import ModelRouter
    from aria.input_analyser import InputAnalyser
    analysis = InputAnalyser().analyse(text)
    tier = ModelRouter().route(analysis, text)
    assert tier.value == exp_tier, f"got={tier.value} exp={exp_tier}"


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 3 — PromptBuilder
# ─────────────────────────────────────────────────────────────────────────────

def test_prompt_builder_structure():
    from aria.prompt_builder import PromptBuilder
    from aria.input_analyser import InputAnalyser

    analysis = InputAnalyser().analyse("Explain transformer attention")
    pkg = PromptBuilder().build(
        user_input="Explain transformer attention",
        analysis=analysis,
        profile={"name": "Vasistha"},
        recent_context=[{"user_input": "hi", "aria_response": "hello"}],
        personality_scores={"openness": 0.8},
        extracted_facts=[{"key": "work", "value": "AI engineer", "confidence": 0.9}],
        behavioural_context={},
        sticky_facts="Works on AI projects",
        convo_summary="Discussed AI concepts",
        goals_summary="Active goals: Build ARIA (60%)",
    )
    assert all(k in pkg for k in ["system", "user", "max_tokens"])
    assert "=== CORE ===" in pkg["system"]
    assert "=== PROFILE ===" in pkg["system"]
    assert "=== CONTEXT ===" in pkg["system"]
    assert "Vasistha" in pkg["system"]
    assert "Build ARIA" in pkg["system"]
    assert isinstance(pkg["max_tokens"], int)


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 4 — AlignmentEngine
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def alignment_engine():
    from aria.alignment_engine import AlignmentEngine
    mock_conn = MagicMock()
    mock_conn.send.side_effect = fake_send
    return AlignmentEngine(mock_conn, threshold=0.6)

def test_alignment_good_response(alignment_engine):
    from aria.input_analyser import InputAnalyser
    analysis = InputAnalyser().analyse("Explain how Python works")
    good = "Python is a high-level interpreted language with dynamic typing."
    r = alignment_engine.evaluate("Explain how Python works", good, analysis, {})
    assert r.passed, f"Expected pass, score={r.score}"
    assert 0.0 <= r.score <= 1.0
    assert not r.bypassed

def test_alignment_bypass_trivial(alignment_engine):
    from aria.input_analyser import InputAnalyser
    analysis = InputAnalyser().analyse("ok")
    r = alignment_engine.evaluate("ok", "Got it!", analysis, {})
    assert r.bypassed
    assert r.score == 1.0

def test_alignment_preamble_penalised(alignment_engine):
    from aria.input_analyser import InputAnalyser
    # Input must be > 2 words or it hits the trivial bypass
    analysis = InputAnalyser().analyse("Please explain how Python programming language works")
    bad = "Great question! Python is an excellent programming language."
    r = alignment_engine.evaluate(
        "Please explain how Python programming language works", bad, analysis, {}
    )
    assert r.checks.get("answer_first", 1.0) < 0.5, \
        f"Expected answer_first < 0.5, got {r.checks.get('answer_first')}, bypassed={r.bypassed}"

def test_satisfaction_detection(alignment_engine):
    pos = alignment_engine.detect_satisfaction("Thanks, that was perfect!")
    neg = alignment_engine.detect_satisfaction("That's wrong and confusing")
    assert pos > 0.5, f"Positive: {pos}"
    assert neg < 0.5, f"Negative: {neg}"


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 5 — ProfileStore
# ─────────────────────────────────────────────────────────────────────────────

def test_profile_store_identity(tmp_store):
    from aria.profile_store import ProfileStore
    store = ProfileStore()
    store.set_identity("name", "Vasistha")
    assert store.get_profile().get("name") == "Vasistha"
    store.close()

def test_profile_store_preferences(tmp_store):
    from aria.profile_store import ProfileStore
    store = ProfileStore()
    store.update_preference("preferred_response_length", "medium")
    assert store.get_preference("preferred_response_length") == "medium"
    store.close()

def test_profile_store_fts_retrieval(tmp_store):
    from aria.profile_store import ProfileStore
    store = ProfileStore()
    store.save_fact("work", "works on AI middleware called ARIA", 0.95, "test")
    facts = store.get_facts_by_keywords("ARIA middleware")
    assert len(facts) > 0, "FTS should return the saved fact"
    store.close()

def test_profile_store_conversation_count(tmp_store):
    from aria.profile_store import ProfileStore
    from aria.input_analyser import InputAnalyser
    store = ProfileStore()
    analysis = InputAnalyser().analyse("Hello ARIA")
    store.save_conversation("Hello ARIA", "Hi!", analysis,
                             satisfaction_score=0.8, alignment_score=0.9)
    assert store.get_conversation_count() >= 1
    store.close()

def test_profile_store_reset(tmp_store):
    from aria.profile_store import ProfileStore
    store = ProfileStore()
    store.save_fact("test", "some fact", 0.9, "test")
    store.reset()
    assert len(store.get_all_memory_facts()) == 0
    assert store.get_conversation_count() == 0
    store.close()


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 6 — GoalEngine
# ─────────────────────────────────────────────────────────────────────────────

def test_goal_lifecycle(tmp_store):
    from aria.profile_store import ProfileStore
    from aria.goal_engine import GoalEngine
    from aria.input_analyser import InputAnalyser
    store = ProfileStore()
    ge = GoalEngine(store)

    # Create
    goal = ge.add_goal("Ship ARIA v1.0", "project", tags=["aria", "github", "release"])
    assert goal.id is not None
    assert goal.status == "active"

    # Read
    goals = ge.get_active_goals()
    assert len(goals) == 1

    # Progress
    ge.update_progress(goal.id, 0.4)
    assert abs(ge.get_active_goals()[0].progress - 0.4) < 0.001

    # Tag conversation (single-lock atomic — M5 fix)
    analysis = InputAnalyser().analyse("push to github")
    store.save_conversation("Push aria release to github", "Done!", analysis)
    cid = store.get_conversation_count()
    tagged = ge.tag_conversation(cid, "Push the aria release to github", "Sounds good")
    assert goal.id in tagged, f"Expected goal tagged, got: {tagged}"

    # Summary
    summary = ge.get_goals_summary_for_prompt()
    assert "Ship ARIA" in summary

    # Complete
    ge.complete_goal(goal.id)
    assert len(ge.get_active_goals()) == 0

    store.close()


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 7 — MemoryManager
# ─────────────────────────────────────────────────────────────────────────────

def test_memory_session_tracking(tmp_store):
    from aria.profile_store import ProfileStore
    from aria.memory_manager import MemoryManager
    store = ProfileStore()
    conn = MagicMock(); conn.send.side_effect = fake_send
    mem = MemoryManager(store, conn)
    mem.add_exchange("Hello!", "Hi there.", "conversation")
    mem.add_exchange("What is ARIA?", "ARIA is middleware.", "quick_answer")
    assert len(mem.get_recent(5)) == 4  # 2 turns × 2 roles
    store.close()

def test_memory_fact_cache(tmp_store):
    from aria.profile_store import ProfileStore
    from aria.memory_manager import MemoryManager
    store = ProfileStore()
    conn = MagicMock(); conn.send.side_effect = fake_send
    mem = MemoryManager(store, conn)
    f1 = mem.get_relevant_facts("ARIA AI middleware project")
    f2 = mem.get_relevant_facts("ARIA AI middleware project")
    assert f1 == f2  # second call hits cache
    store.close()

def test_memory_behavioural_patterns(tmp_store):
    from aria.profile_store import ProfileStore
    from aria.memory_manager import MemoryManager
    from aria.input_analyser import InputAnalyser
    store = ProfileStore()
    conn = MagicMock(); conn.send.side_effect = fake_send
    mem = MemoryManager(store, conn)
    analysis = InputAnalyser().analyse("Tell me about neural networks")
    mem.update_behavioural_patterns("Tell me about neural networks", analysis)
    assert "avg_message_length" in mem.get_behavioural_context()
    store.close()


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 8 — ToolMemory
# ─────────────────────────────────────────────────────────────────────────────

def test_tool_memory_efficacy(tmp_store):
    from aria.profile_store import ProfileStore
    from aria.tool_memory import ToolMemory
    store = ProfileStore()
    tm = ToolMemory(store)

    for _ in range(4):
        tm.record("web_search", "ARIA architecture", was_useful=True, intent_type="deep_help")
    tm.record("web_search", "ARIA architecture", was_useful=False, intent_type="deep_help")

    best = tm.get_best_tool_for_intent("deep_help")
    assert best == "web_search", f"Expected web_search, got {best}"

    stats = tm.get_tool_stats()
    assert len(stats) > 0
    assert abs(stats[0]["success_rate"] - 0.8) < 0.01, f"Rate={stats[0]['success_rate']}"
    store.close()


# ─────────────────────────────────────────────────────────────────────────────
# SUITE 9 — Full Engine Pipeline (end-to-end, all 4 prompt types)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("prompt", [
    "What is 2 + 2?",
    "Explain how transformers work in NLP",
    "Write a Python function to reverse a string",
    "My name is Vasistha and I am building an AI project called ARIA",
])
def test_full_engine_pipeline(tmp_store, prompt):
    from aria.core_engine import AriaEngine

    with patch("aria.ai_connector.AIConnector.send",        side_effect=fake_send), \
         patch("aria.ai_connector.AIConnector.send_stream", side_effect=fake_send_stream):

        engine = AriaEngine()
        updates  = list(engine.process_message(prompt))
        statuses = [u.get("status") for u in updates]

        assert "streaming" in statuses,  f"No streaming event for: {prompt!r}"
        assert "complete"  in statuses,  f"No complete event for: {prompt!r}"

        complete = next(u for u in updates if u.get("status") == "complete")
        assert len(complete.get("full_text", "")) > 0,  "Empty response text"
        assert "alignment_score" in complete,           "Missing alignment_score"
        assert 0.0 <= complete["alignment_score"] <= 1.0

        engine.close()
