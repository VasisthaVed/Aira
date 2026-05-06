"""
ARIA — Alignment & Quality Engine
Evaluates every response for alignment to intent/tone AND 
detects user satisfaction/dissatisfaction in follow-up messages.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional

# Simple acknowledgements that don't need alignment checking
BYPASS_INPUTS = {
    "ok", "okay", "k", "thanks", "thank you", "got it", "cool", "nice",
    "great", "perfect", "alright", "sure", "yep", "yup", "yes", "no",
    "nah", "nope", "bye", "quit", "exit", "hi", "hello", "hey",
}

LENGTH_BRACKETS = {
    "very_short": (0, 40),
    "short":      (0, 120),
    "medium":     (40, 350),
    "long":       (200, 5000),
}

@dataclass
class AlignmentResult:
    score: float
    passed: bool
    checks: Dict[str, float] = field(default_factory=dict)
    mismatches: List[str] = field(default_factory=list)
    correction_hints: str = ""
    bypassed: bool = False

class AlignmentEngine:

    VOICE_MAP = {
        "Response starts with preamble": "Response starts with filler, not your answer.",
        "Expected very_short length": "This is longer than you asked for.",
        "Expected short length": "Response is more detailed than requested.",
        "Intent mismatch": "May not directly answer what you asked.",
        "Tone mismatch": "Tone doesn't quite match your style.",
    }

    def __init__(self, connector, threshold: float = 0.6):
        self._connector = connector
        self.threshold = threshold

    # ── ALIGNMENT (PRE-DELIVERY) ──────────────────────────────────────────────

    def evaluate(self, user_input: str, ai_response: str, analysis, personality_scores: Dict[str, float]) -> AlignmentResult:
        clean = user_input.strip().lower().rstrip(".,!?")
        if clean in BYPASS_INPUTS or len(user_input.split()) <= 2:
            return AlignmentResult(score=1.0, passed=True, bypassed=True, checks={"bypassed": 1.0})

        checks: Dict[str, float] = {}
        mismatches: List[str] = []

        checks["answer_first"] = self._check_answer_first(ai_response)
        if checks["answer_first"] < 0.5:
            mismatches.append("Response starts with preamble instead of the answer.")

        checks["length"] = self._check_length(ai_response, analysis.response_length_target)
        if checks["length"] < 0.5:
            mismatches.append(f"Expected {analysis.response_length_target} length, got {len(ai_response.split())} words.")

        if analysis.response_length_target == "very_short":
            llm_result = None
        else:
            llm_result = self._llm_evaluate(user_input, ai_response, analysis, personality_scores)
            
        if llm_result:
            checks.update(llm_result)
            if checks.get("intent_match", 0) < 0.5: mismatches.append("Intent mismatch.")
            if checks.get("tone_match", 0) < 0.5: mismatches.append("Tone mismatch.")

        score = (
            checks.get("intent_match", 0.7) * 0.40 +
            checks.get("tone_match", 0.7) * 0.30 +
            checks.get("length", 0.7) * 0.20 +
            checks.get("answer_first", 0.7) * 0.10
        )
        score = round(min(1.0, max(0.0, score)), 2)

        return AlignmentResult(
            score=score,
            passed=score >= self.threshold,
            checks=checks,
            mismatches=mismatches,
            correction_hints=" | ".join(mismatches) if mismatches else ""
        )

    def _check_answer_first(self, response: str) -> float:
        preamble = r"^(great question|that'?s a|good question|of course|sure thing|well,|so,)"
        return 0.2 if re.match(preamble, response.strip().lower()) else 1.0

    def _check_length(self, response: str, expected: str) -> float:
        count = len(response.split())
        low, high = LENGTH_BRACKETS.get(expected, (0, 5000))
        return 1.0 if low <= count <= high else 0.5

    def _llm_evaluate(self, user_input, ai_response, analysis, personality) -> Optional[Dict[str, float]]:
        pkg = {
            "system": "Score AI response 0.0-1.0 for 'intent_match' and 'tone_match'. Return JSON only.",
            "user": f"User: {user_input}\nExpected: {analysis.intent_type}, {analysis.tone}\nAI: {ai_response[:300]}",
            "max_tokens": 80
        }
        try:
            res, _ = self._connector.send(pkg)
            match = re.search(r'\{[^}]+\}', res)
            return json.loads(match.group(0)) if match else None
        except Exception:
            return None

    # ── SATISFACTION (POST-DELIVERY) ──────────────────────────────────────────

    def detect_satisfaction(self, user_follow_up: str) -> float:
        """
        Heuristic-based satisfaction score (0.0 to 1.0).
        Positive signals (thanks, great) vs Negative signals (wrong, stop, confusing).
        """
        t = user_follow_up.lower()
        positive = ["thanks", "thank you", "great", "perfect", "good", "correct", "fixed"]
        negative = ["wrong", "incorrect", "stop", "no", "confusing", "bad", "slow", "error"]
        
        pos_count = sum(1 for w in positive if w in t)
        neg_count = sum(1 for w in negative if w in t)
        
        score = 0.5 + (pos_count * 0.1) - (neg_count * 0.2)
        return max(0.0, min(1.0, score))

    def build_correction_prompt(self, original_pkg: Dict, mismatches: List[str]) -> Dict:
        hints = "\n[ALIGNMENT CORRECTION: " + " | ".join(mismatches) + "]"
        return {
            "system": original_pkg["system"] + hints,
            "user": original_pkg["user"],
            "max_tokens": original_pkg["max_tokens"]
        }

    def get_aria_voice_comment(self, mismatches: List[str], score: float) -> Optional[str]:
        if score >= self.threshold or score < 0.4 or not mismatches:
            return None
        
        for mismatch in mismatches:
            for key, comment in self.VOICE_MAP.items():
                if key in mismatch:
                    return f"[ARIA] {comment} Sending anyway."
                    
        return f"[ARIA] Response alignment is a bit low ({score}). Sending anyway."
