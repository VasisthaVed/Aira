"""
ARIA — Model Router
Decides which "brain" to use based on intent, complexity, and privacy settings.
"""

import os
import re
from enum import Enum
from typing import Any

class ModelTier(Enum):
    LOCAL = "local"
    CLOUD_FAST = "cloud_fast"
    CLOUD_EXPERT = "cloud_expert"

COMPLEXITY_KEYWORDS = {
    "implement": 2, "architect": 3, "debug": 1,
    "design": 2, "optimize": 2, "refactor": 2,
    "system": 1, "scale": 2, "concurrent": 3,
    "security": 2, "vulnerability": 3, "exploit": 3,
    "algorithm": 2, "performance": 1
}

class ModelRouter:
    def __init__(self, offline_mode: bool = False):
        # Offline mode can be passed in or detected from env
        self.offline_mode = offline_mode or (os.environ.get("ARIA_OFFLINE") == "true")

    def route(self, analysis: Any, user_input: str) -> ModelTier:
        """
        Maps AnalysisResult + input complexity to a ModelTier.
        """
        # 1. Respect Offline Lock
        if self.offline_mode:
            return ModelTier.LOCAL

        # 2. Base Tier from Intent
        # quick_answer, conversation -> LOCAL
        # ideas, task -> CLOUD_FAST
        # deep_help -> CLOUD_EXPERT
        
        base_map = {
            "quick_answer": ModelTier.LOCAL,
            "conversation": ModelTier.LOCAL,
            "ideas":        ModelTier.CLOUD_FAST,
            "task":         ModelTier.CLOUD_FAST,
            "deep_help":    ModelTier.CLOUD_EXPERT
        }
        
        tier = base_map.get(analysis.intent_type, ModelTier.LOCAL)

        # 3. Complexity Score Bump
        score = self.calculate_complexity_score(user_input)
        
        if score >= 3:
            # Escalation path
            if tier == ModelTier.LOCAL:
                tier = ModelTier.CLOUD_FAST
            elif tier == ModelTier.CLOUD_FAST:
                tier = ModelTier.CLOUD_EXPERT

        # 4. Urgency Modifier
        # If it's extremely urgent, we might prefer CLOUD_FAST even if it's deep_help
        if analysis.urgency >= 5 and tier == ModelTier.CLOUD_EXPERT:
            tier = ModelTier.CLOUD_FAST

        return tier

    def calculate_complexity_score(self, text: str) -> int:
        """
        Weighted score based on developer-provided keywords.
        """
        words = re.findall(r"\b\w+\b", text.lower())
        score = sum(COMPLEXITY_KEYWORDS.get(w, 0) for w in words)
        
        # Add bonus for code blocks
        if "```" in text:
            score += 2
            
        # Add bonus for long queries (> 50 words)
        if len(words) > 50:
            score += 1
            
        return score

    def get_backend_name(self, tier: ModelTier, config: Any) -> str:
        """
        Maps the tier to the backend string. 
        If a global backend is set (like 'auto', 'xai', 'openai'), it respects that choice.
        """
        global_backend = config.get("backend", "auto")
        
        # If the user explicitly chose a backend (or 'auto'), use it.
        # This prevents forcing 'ollama' when the user has an API key.
        if global_backend != "hybrid":
            return global_backend
            
        # Legacy hybrid routing (if ever implemented)
        if tier == ModelTier.LOCAL:
            return "ollama"
        if tier == ModelTier.CLOUD_FAST:
            return "gemini_free"
        if tier == ModelTier.CLOUD_EXPERT:
            return "openai"
        return "gemini_free"
