# ARIA v1.0 — reviewed 2026-04-28
"""
ARIA — Input Analyser
Phase 1: Rule-based intent, tone, urgency, topics (pure stdlib).
Phase 2: Optional TF-IDF + LogisticRegression classifier trained on user history.
         Falls back gracefully to rule-based if model not trained yet.
"""

import re
import os
import pickle
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

ARIA_DIR   = Path.home() / ".aria"
MODEL_PATH = ARIA_DIR / "intent_model.pkl"
MIN_TRAIN_SAMPLES = 20   # min conversations before ML training kicks in


@dataclass
class AnalysisResult:
    intent_type: str
    urgency: int
    tone: str
    response_length_target: str
    context_topics: List[str] = field(default_factory=list)

    def __str__(self):
        return (f"[intent: {self.intent_type} | urgency: {self.urgency} "
                f"| tone: {self.tone} | length: {self.response_length_target} "
                f"| topics: {', '.join(self.context_topics) or 'none'}]")


class InputAnalyser:

    def analyse(self, text: str) -> AnalysisResult:
        # Try ML first; fall back to rule-based
        ml_intent = self._ml_predict_intent(text)
        intent    = ml_intent if ml_intent else self._detect_intent(text)
        urgency   = self._detect_urgency(text)
        
        # Tone is now primarily handled by the Engine/USC for context,
        # but we keep a simplified rule for the prompt builder.
        tone      = "casual" if urgency < 4 else "professional"
        length    = self._map_length(intent, urgency)
        topics    = self._detect_topics(text)

        return AnalysisResult(
            intent_type=intent,
            urgency=urgency,
            tone=tone,
            response_length_target=length,
            context_topics=topics,
        )
    # ── INTENT ────────────────────────────────────────────────────────────────

    def _detect_intent(self, text: str) -> str:
        t = text.lower()
        if "?" in t: return "quick_answer"
        if any(w in t for w in ["explain", "how", "why"]): return "deep_help"
        if any(w in t for w in ["write", "code", "create", "fix"]): return "task"
        return "ideas"

    # ── URGENCY ───────────────────────────────────────────────────────────────

    def _detect_urgency(self, text: str) -> int:
        t = text.lower()
        if any(w in t for w in ["now", "asap", "fast", "urgent"]): return 5
        if len(text.split()) < 5: return 3
        return 1

    # ── TOPICS ────────────────────────────────────────────────────────────────

    def _detect_topics(self, text: str) -> List[str]:
        # Simple keyword matching for common categories
        t = text.lower()
        mapping = {
            "coding": ["python", "code", "bug", "script"],
            "work": ["job", "meeting", "boss"],
            "personal": ["feel", "happy", "life"]
        }
        found = [k for k, v in mapping.items() if any(w in t for w in v)]
        return found[:2]

    # ── LENGTH ────────────────────────────────────────────────────────────────

    def _map_length(self, intent: str, urgency: int) -> str:
        if intent == "quick_answer" and urgency >= 3:
            return "very_short"
        if intent == "quick_answer":
            return "short"
        if intent == "ideas":
            return "short"
        if intent == "task":
            return "medium"
        if intent == "conversation":
            return "short"
        if intent == "deep_help":
            return "long"
        return "short"

    # ── ML CLASSIFIER (Phase 2) ───────────────────────────────────────────────

    def train_from_history(self, conversations: list):
        """
        Train a TF-IDF + LogisticRegression intent classifier from saved history.
        Requires >= MIN_TRAIN_SAMPLES conversations with known intents.
        Saves model to ~/.aria/intent_model.pkl.
        Falls back silently if scikit-learn not installed.
        """
        if len(conversations) < MIN_TRAIN_SAMPLES:
            return

        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import Pipeline

            texts   = [c["user_input"]  for c in conversations if c.get("user_input")]
            labels  = [c["intent_type"] for c in conversations if c.get("intent_type")]

            if len(set(labels)) < 2:
                return  # need at least 2 classes

            pipeline = Pipeline([
                ("tfidf", TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    max_features=2500,
                    sublinear_tf=True,
                )),
                ("clf", LogisticRegression(
                    max_iter=1000,
                    class_weight="balanced",
                )),
            ])
            pipeline.fit(texts, labels)

            ARIA_DIR.mkdir(exist_ok=True)
            with open(MODEL_PATH, "wb") as f:
                pickle.dump(pipeline, f)

            self._ml_model = pipeline

        except ImportError:
            pass  # scikit-learn not installed; rule-based continues
        except Exception:
            pass  # any training failure is non-fatal

    def _load_ml_model(self) -> Optional[object]:
        """Load trained model from disk if it exists."""
        if not MODEL_PATH.exists():
            return None
        try:
            with open(MODEL_PATH, "rb") as f:
                return pickle.load(f)
        except Exception:
            return None

    def _ml_predict_intent(self, text: str) -> Optional[str]:
        """Use ML model if available; return None to fall back to rules if low confidence (0.6)."""
        model = getattr(self, "_ml_model", None) or self._load_ml_model()
        if model is None:
            return None
        try:
            # Get probabilities for all classes
            probs = model.predict_proba([text])[0]
            max_prob = max(probs)
            
            if max_prob < 0.6:
                return None  # Fallback to rules if uncertain
                
            return model.predict([text])[0]
        except Exception:
            return None

