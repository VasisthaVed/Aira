from typing import Dict, Any, List, Optional

# ──Sacred Rules ──
ANSWER_FIRST = (
    "Answer first in 1-2 sentences. Only add detail if explicitly asked. "
    "No preamble. No 'Great question'. No acknowledgement. Start with the answer."
)

TONE_INSTRUCTIONS = {
    "casual":        "Tone: Conversational, friendly, concise.",
    "professional":  "Tone: Precise, professional, expert.",
}

LENGTH_INSTRUCTIONS = {
    "very_short": "Limit: Max 2 sentences. No lists.",
    "short":      "Limit: Under 100 words. Max 5 bullets.",
    "medium":     "Limit: Thorough but concise. No filler.",
    "long":       "Limit: Comprehensive. Use headers.",
}

MAX_TOKENS_MAP = {
    "very_short": 80,
    "short":      200,
    "medium":     600,
    "long":       2000,
}

class PromptBuilder:

    def build(
        self,
        user_input: str,
        analysis,
        profile: Dict[str, Any],
        recent_context: Optional[List[Dict]] = None,
        personality_scores: Optional[Dict[str, float]] = None,
        extracted_facts: Optional[List[Dict]] = None,
        behavioural_context: Optional[Dict[str, Any]] = None,
        sticky_facts: str = "",
        convo_summary: str = "",
        goals_summary: str = "",
    ) -> Dict[str, Any]:
        """
        Returns {"system": str, "user": str, "max_tokens": int}
        Enforces a strict 3-layer token budget (~300 tokens total).
        """
        system = self._build_3_layer_system(
            analysis, profile, recent_context,
            personality_scores, extracted_facts, behavioural_context,
            sticky_facts, convo_summary, goals_summary
        )
        return {
            "system":     system,
            "user":       user_input,
            "max_tokens": MAX_TOKENS_MAP.get(analysis.response_length_target, 200),
        }

    def _build_3_layer_system(
        self, analysis, profile, recent_context,
        personality_scores, extracted_facts, behavioural_context,
        sticky_facts, convo_summary, goals_summary
    ) -> str:
        
        # --- LEVEL 1: STATIC CORE (Budget: ~400 chars) ---
        l1_parts = [
            "You are ARIA (Adaptive Reasoning & Intent Architecture).",
            ANSWER_FIRST,
            TONE_INSTRUCTIONS.get(analysis.tone, TONE_INSTRUCTIONS["casual"]),
            LENGTH_INSTRUCTIONS.get(analysis.response_length_target, LENGTH_INSTRUCTIONS["short"]),
            "TOOLS: To execute Python code, wrap it in <code>...</code> tags. ",
            'To write a file, use <write_file path="name.txt">content</write_file>.',
            "The output will be shown to the user."
        ]
        l1 = "\n".join(l1_parts)[:400]

        # --- LEVEL 2: USER PROFILE / STICKY (Budget: ~320 chars) ---
        name = profile.get("name", "User")
        l2_parts = [f"Interacting with: {name}"]
        
        # Sticky facts from MEMORY.md (Truncated to 150 chars)
        if sticky_facts:
            l2_parts.append(f"Sticky Facts: {sticky_facts[:150]}")
        
        # Active goals (from GoalEngine)
        if goals_summary:
            l2_parts.append(goals_summary)
            
        # Personality modifier (Problem 2)
        if personality_scores:
            try:
                from aria.personality_profiler import PersonalityProfiler
                modifier = PersonalityProfiler().get_personality_prompt_modifier(personality_scores)
                if modifier: l2_parts.append(modifier)
            except ImportError:
                pass
            
        l2 = "\n".join(l2_parts)[:320]

        # --- LEVEL 3: DYNAMIC CONTEXT (Budget: ~480 chars) ---
        l3_parts = []
        
        # Convo Summary (Truncated to 200 chars)
        if convo_summary:
            l3_parts.append(f"Summary: {convo_summary[:200]}")
        
        # Recent turns (last 3)
        if recent_context:
            ctx_lines = []
            for turn in recent_context[-3:]:
                u = (turn.get("user_input") or turn.get("content") or "")[:50]
                a = (turn.get("aria_response") or "")[:50]
                if u: ctx_lines.append(f"U: {u} | A: {a}")
            if ctx_lines: l3_parts.append("Recent:\n" + "\n".join(ctx_lines))

        # Retrieved semantic facts (Context Layer)
        if extracted_facts:
            fact_lines = [f"{f['key']}: {f['value']}" for f in extracted_facts[:2]]
            if fact_lines: l3_parts.append("Context: " + " | ".join(fact_lines))

        if analysis.context_topics:
            l3_parts.append(f"Topics: {', '.join(analysis.context_topics[:2])}")

        l3 = "\n".join(l3_parts)[:480]

        return f"=== CORE ===\n{l1}\n\n=== PROFILE ===\n{l2}\n\n=== CONTEXT ===\n{l3}"
