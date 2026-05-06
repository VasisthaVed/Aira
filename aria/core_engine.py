# ARIA v1.0 — reviewed 2026-04-28
"""
ARIA — Core Engine
The single source of truth for the ARIA conversation loop.
Consolidates logic previously duplicated in main.py and ui_logic.py.
"""

import logging
import threading
import json
from typing import Dict, Any, Generator, Optional

from aria.profile_store import ProfileStore
from aria.memory_manager import MemoryManager
from aria.input_analyser import InputAnalyser
from aria.ai_connector import AIConnector
from aria.prompt_builder import PromptBuilder
from aria.alignment_engine import AlignmentEngine
from aria.model_router import ModelRouter, ModelTier
from aria.goal_engine import GoalEngine
from aria.session_annotator import SessionAnnotator
from aria.tool_memory import ToolMemory
from aria.config import Config

logger = logging.getLogger("aria.engine")

PERSONALITY_STORE_KEY = "personality_scores"

class AriaEngine:
    def __init__(self, backend: Optional[str] = None, api_key: Optional[str] = None):
        self.config = Config()
        self.config.load()
        
        # Use provided or config-based settings
        selected_backend = backend or self.config.get("backend", "gemini_free")
        
        self.store     = ProfileStore()
        self.connector = AIConnector(backend=selected_backend, api_key=api_key)
        self.memory    = MemoryManager(self.store, self.connector)
        self.analyser  = InputAnalyser()
        self.builder   = PromptBuilder()
        self.router    = ModelRouter()
        self.goal_engine = GoalEngine(self.store)
        self.session_annotator = SessionAnnotator(self.store, self.connector)
        self.tool_memory = ToolMemory(self.store)
        
        threshold = float(self.config.get("alignment_threshold", 0.6))
        self.alignment = AlignmentEngine(self.connector, threshold=threshold)

        self._last_alignment_score = 1.0
        self._last_user_input = ""  # previous turn's input, used as follow-up signal
        self.session_stats = {"local": 0, "cloud": 0}
        self._bg_threads = []

    def process_message(self, user_input: str) -> Generator[Dict[str, Any], None, None]:
        """
        Main generator for a single interaction.
        Yields status updates and streaming response chunks.
        """
        if not user_input.strip():
            return

        # 1. Intent Analysis
        yield {"status": "analysing", "message": "Analysing intent..."}
        analysis = self.analyser.analyse(user_input)
        
        # 2. Routing
        tier = self.router.route(analysis, user_input)
        backend = self.router.get_backend_name(tier, self.config)
        self.connector.switch_backend(backend)
        
        # Track stats
        if tier == ModelTier.LOCAL:
            self.session_stats["local"] += 1
        else:
            self.session_stats["cloud"] += 1

        # 3. Gather Context
        yield {
            "status": "context", 
            "message": f"[{analysis.intent_type}] Routing to {tier.value.upper()}...",
            "tier": tier.value,
            "stats": self.session_stats
        }
        
        profile        = self.store.get_profile()
        recent_context = self.store.get_recent_context(3)
        behavioural    = self.memory.get_behavioural_context()
        facts          = self.memory.get_relevant_facts(user_input)
        sticky_facts   = self.memory.get_sticky_memory_content()
        convo_summary  = self.store.get_preference("active_conversation_summary") or ""
        goals_summary  = self.goal_engine.get_goals_summary_for_prompt()

        raw_personality = self.store.get_preference(PERSONALITY_STORE_KEY)
        try:
            personality_scores = json.loads(raw_personality) if raw_personality else {}
        except Exception:
            personality_scores = {}

        # 4. Build Prompt
        prompt_pkg = self.builder.build(
            user_input          = user_input,
            analysis            = analysis,
            profile             = profile,
            recent_context      = recent_context,
            personality_scores  = personality_scores,
            extracted_facts     = facts,
            behavioural_context = behavioural,
            sticky_facts        = sticky_facts,
            convo_summary       = convo_summary,
            goals_summary       = goals_summary,
        )

        # 5. Stream Response
        yield {"status": "thinking", "message": f"Brain: {backend.upper()}"}
        
        full_response = ""
        final_stats = {"tokens": 0}
        
        for chunk in self.connector.send_stream(prompt_pkg):
            if isinstance(chunk, dict):
                final_stats.update(chunk)
            else:
                full_response += chunk
                yield {"status": "streaming", "chunk": chunk, "full_text": full_response}

        # 6. Alignment Check
        yield {"status": "aligning", "message": "Checking alignment..."}
        alignment = self.alignment.evaluate(
            user_input, full_response, analysis, personality_scores
        )
        self._last_alignment_score = alignment.score

        # 7. Tool Execution — Usefulness Layer
        if "<write_file" in full_response:
            yield {"status": "executing", "message": "Writing file..."}
            try:
                import re
                from aria.tools.file_ops import write_file
                match = re.search(r'<write_file path="(.*?)">(.*?)</write_file>', full_response, re.DOTALL)
                if match:
                    path, content = match.groups()
                    res = write_file(path.strip(), content.strip())
                    yield {"status": "tool_result", "tool": "write_file", "output": res, "full_text": full_response}
            except Exception as e:
                yield {"status": "tool_result", "tool": "write_file", "output": f"[!] File Error: {e}", "full_text": full_response}

        if "<code>" in full_response and "</code>" in full_response:
            yield {"status": "executing", "message": "Executing requested code..."}
            try:
                import re
                from aria.tools.python_repl import execute_python
                code_match = re.search(r"<code>(.*?)</code>", full_response, re.DOTALL)
                if code_match:
                    code = code_match.group(1).strip()
                    tool_result = execute_python(code)
                    yield {"status": "tool_result", "tool": "python_repl", "output": tool_result, "full_text": full_response}
            except Exception as e:
                yield {"status": "tool_result", "tool": "python_repl", "output": f"[!] Execution Error: {e}", "full_text": full_response}

        # 9. Auto-Escalation — Fallback Safety Net
        if not alignment.passed and not alignment.bypassed:
            can_escalate = (tier == ModelTier.LOCAL) or (tier == ModelTier.CLOUD_FAST)
            
            if can_escalate and alignment.score < 0.4:
                yield {
                    "status": "escalating", 
                    "message": "Low alignment. Escalating to Cloud Expert...",
                    "old_score": alignment.score
                }
                
                # Switch to actual expert backend
                expert_backend = self.router.get_backend_name(ModelTier.CLOUD_EXPERT, self.config)
                self.connector.switch_backend(expert_backend)
                if tier == ModelTier.LOCAL:
                    self.session_stats["cloud"] += 1
                
                recalibrate_pkg = self.alignment.build_correction_prompt(
                    prompt_pkg, alignment.mismatches
                )
                
                full_response = ""
                for chunk in self.connector.send_stream(recalibrate_pkg):
                    if isinstance(chunk, dict):
                        final_stats.update(chunk)
                    else:
                        full_response += chunk
                        yield {"status": "streaming_recal", "chunk": chunk, "full_text": full_response}
                
                # Final re-eval
                retry_align = self.alignment.evaluate(
                    user_input, full_response, analysis, personality_scores
                )
                self._last_alignment_score = retry_align.score
                yield {"status": "recalibrated", "score": retry_align.score, "full_text": full_response}
            else:
                # Just show the low alignment badge without escalating
                voice_comment = self.alignment.get_aria_voice_comment(alignment.mismatches, alignment.score)
                if voice_comment:
                    full_response = f"{voice_comment}\n\n{full_response}"
                    
                yield {
                    "status": "alignment_low", 
                    "score": alignment.score, 
                    "mismatches": alignment.mismatches,
                    "full_text": full_response,
                    "voice_comment": voice_comment
                }

        # 10. Final Result
        yield {
            "status": "complete", 
            "full_text": full_response, 
            "stats": final_stats,
            "alignment_score": self._last_alignment_score,
            "session_stats": self.session_stats,
            "tier": tier.value
        }

        # 9. Background Tasks
        t = threading.Thread(
            target=self._run_background_tasks,
            args=(user_input, full_response, analysis, personality_scores,
                  self._last_alignment_score, self._last_user_input),
            daemon=True
        )
        t.start()
        self._bg_threads.append(t)
        # Cleanup finished threads
        self._bg_threads = [thread for thread in self._bg_threads if thread.is_alive()]
        self._last_user_input = user_input

    def _run_background_tasks(self, user_input: str, response: str, analysis, personality_scores: Dict, alignment_score: float, prev_user_input: str = "") -> None:
        """Unified background task logic."""
        try:
            # Satisfaction is measured on the *follow-up* input (the current message
            # reacting to ARIA's previous response). First message gets a neutral 0.5.
            sat_score = self.alignment.detect_satisfaction(prev_user_input) if prev_user_input else 0.5

            # Memory extraction (LLM)
            self.memory.extract_facts_llm(user_input, response, self.connector)
            
            # Patterns
            self.memory.update_behavioural_patterns(user_input, analysis)

            # DB Save
            self.store.save_conversation(
                user_input, response, analysis,
                satisfaction_score=sat_score,
                alignment_score=alignment_score,
            )
            
            # Session update
            self.memory.add_exchange(user_input, response, analysis.intent_type)
            
            # Preference updates
            self.store.add_token_stats(response)

            # Milestones
            count = self.store.get_conversation_count()
            if count % 5 == 0:
                self.store.infer_preferences()
                
            # Goal Engine and Session Annotator
            active_goals = self.goal_engine.get_active_goals()
            self.goal_engine.tag_conversation(count, user_input, response)
            self.session_annotator.write(count, user_input, response, active_goals)

        except Exception as e:
            logger.warning(f"Background task error: {e}")

    def close(self) -> None:
        """Wait for background tasks to finish and close the store."""
        for t in self._bg_threads:
            if t.is_alive():
                t.join(timeout=5.0)
        self.store.close()
