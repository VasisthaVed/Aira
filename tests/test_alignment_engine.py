import pytest
from aria.alignment_engine import AlignmentEngine
from aria.input_analyser import AnalysisResult

def test_bypass_short_inputs(mock_connector):
    ae = AlignmentEngine(mock_connector, threshold=0.6)
    analysis = AnalysisResult("conversation", 1, "casual", "short")
    result = ae.evaluate("ok", "Sure!", analysis, {})
    assert result.bypassed is True
    assert result.score == 1.0

def test_low_alignment_cold_start(mock_connector):
    mock_connector.send.return_value = ('{"intent_match": 0.1, "tone_match": 0.1}', {})
    ae = AlignmentEngine(mock_connector, threshold=0.6)
    analysis = AnalysisResult("quick_answer", 5, "casual", "short")
    result = ae.evaluate("what time is it?", "A " * 500, analysis, {})
    assert result.score < 0.6

def test_correction_prompt_structure(mock_connector):
    ae = AlignmentEngine(mock_connector)
    pkg = {"system": "base", "user": "test", "max_tokens": 100}
    corrected = ae.build_correction_prompt(pkg, ["Too long"])
    assert "ALIGNMENT CORRECTION" in corrected["system"]
    assert corrected["user"] == "test"

def test_aria_voice_fires(mock_connector):
    ae = AlignmentEngine(mock_connector, threshold=0.7)
    comment = ae.get_aria_voice_comment(
        ["Expected short length, got 450 words."], score=0.55
    )
    assert comment is not None
    assert comment.startswith("[ARIA]")
    assert len(comment.split("\n")) == 1
