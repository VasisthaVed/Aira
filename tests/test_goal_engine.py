import pytest
from aria.goal_engine import GoalEngine
from aria.profile_store import ProfileStore

def test_goal_lifecycle(tmp_store):
    ge = GoalEngine(tmp_store)
    goal = ge.add_goal("Ship ARIA v4", "project", tags=["aria", "python"])
    
    assert goal.status == "active"
    assert goal.title == "Ship ARIA v4"
    
    goals = ge.get_active_goals()
    assert len(goals) == 1
    
    summary = ge.get_goals_summary_for_prompt()
    assert "Ship ARIA v4" in summary
    
    # Complete goal
    ge.complete_goal(goal.id)
    assert len(ge.get_active_goals()) == 0
    assert ge.get_goals_summary_for_prompt() == ""
