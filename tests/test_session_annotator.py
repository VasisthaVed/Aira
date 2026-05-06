import pytest
from aria.session_annotator import SessionAnnotator
from unittest.mock import Mock

def test_annotation_write(tmp_store, mock_connector):
    # Setup mock
    mock_connector.send.return_value = (
        '{"decisions": "User chose Python", "new_user_facts": ["Prefers Python"], '
        '"goal_progress": {}, "preferences_noted": null}', {}
    )
    
    sa = SessionAnnotator(tmp_store, mock_connector)
    sa.write(1, "should I use Python?", "Yes, Python is great.", [])
    
    annotations = sa.get_recent_annotations(1)
    assert len(annotations) == 1
    assert annotations[0]["decisions"] == "User chose Python"
    
    # Handle LLM failure gracefully
    mock_connector.send.side_effect = Exception("LLM Error")
    sa.write(2, "Test error handling", "Nothing to see here.", [])
    
    annotations = sa.get_recent_annotations(5)
    assert len(annotations) == 1 # Still just 1 annotation, no crash
