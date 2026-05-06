# ARIA v1.0 — reviewed 2026-04-28
"""
ARIA — Memory Manager
Unified Memory Architecture: Handles Short-term (Session), Long-term (Semantic/SQLite), 
and Archival (File/Sticky) memory in one place.
"""

import datetime
import json
import logging
import queue
import threading
import time
import os
from typing import Dict, List, Optional, Any
from aria.ai_connector import AIConnector

logger = logging.getLogger("aria.memory")

# ── USC PROMPTS ──────────────────────────────────────────────────────────────

MEMORY_EXTRACTION_PROMPT = """
You are ARIA's Memory Engine. Extract structured facts from the interaction.
Return ONLY a JSON list of objects:
[{"category": "preference|identity|work|habit|like|dislike", "entity": "string", "fact": "string"}]

Rules:
1. ONLY extract meaningful, long-term facts.
2. "Entity" should be the core subject.
3. If no facts are found, return [].
"""

MEMORY_MERGE_PROMPT = """
You are ARIA's Memory Resolver.
New fact: {new_fact}
Existing facts about '{entity}':
{existing_facts}

Return ONLY a JSON object: {{"action": "insert|update|discard", "fact": "the final fact text"}}
"""

COMPACTION_PROMPT = """
Summarize the following conversation history into a concise 3-sentence summary 
that captures the core user intent and emotional state.
"""

CACHE_MAX_SIZE = 100

class MemoryManager:

    def __init__(self, profile_store, connector=None):
        self._store = profile_store
        self._connector = connector or AIConnector()
        self._session: List[Dict[str, Any]] = []
        self.session_lock = threading.RLock()
        
        self._queue: queue.Queue = queue.Queue()
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()
        
        # Ensure base directories exist
        self.memory_file = "MEMORY.md"
        self.logs_dir = "logs/interactions"
        os.makedirs(self.logs_dir, exist_ok=True)
        
        self._fact_cache: Dict[str, tuple] = {}
        self._sticky_content = ""
        if os.path.exists(self.memory_file):
            with open(self.memory_file, "r", encoding="utf-8") as f:
                self._sticky_content = f.read()
        
        self._ensure_tables()
        self._init_mem0()

    def _ensure_tables(self):
        self._store.init_memory_tables()

    # ── SEMANTIC LAYER (Mem0 Wrapper) ─────────────────────────────────────────

    def _init_mem0(self):
        """Initialize Mem0 if available, else fallback."""
        self.mem0 = None
        try:
            from mem0 import Memory
            self.mem0 = Memory()
            logger.info("Mem0 initialized.")
        except Exception:
            logger.info("Mem0 unavailable. Using SQLite only.")

    # ── LAYER 1: SESSION & COMPACTION ─────────────────────────────────────────

    def add_exchange(self, user_input: str, response: str, intent: str) -> None:
        with self.session_lock:
            self._session.append({
                "role": "user",
                "content": user_input,
                "aria_response": response,
                "intent": intent,
                "timestamp": datetime.datetime.now().isoformat(),
            })
            self._session.append({
                "role": "assistant",
                "content": response,
                "intent": intent,
                "timestamp": datetime.datetime.now().isoformat(),
            })
            
            if len(self._session) > 20:
                # Copy data for compaction outside of lock
                history_to_compact = self._session[:-6]
                self._session = self._session[-6:]
        
                # Release lock before LLM call
                threading.Thread(
                    target=self._compact_session_async,
                    args=(history_to_compact,),
                    daemon=True
                ).start()

    def _compact_session_async(self, history: List[Dict[str, Any]]) -> None:
        """Run compaction in a separate thread to avoid blocking session_lock."""
        try:
            text = "\n".join([f"{m['role']}: {m['content']}" for m in history])
            summary, _ = self._connector.send({"system": COMPACTION_PROMPT, "user": text, "max_tokens": 150})
            self._store.update_preference("active_conversation_summary", summary)
        except Exception as e:
            logger.warning(f"Session compaction failed: {e}")

    def get_recent(self, n: int = 5) -> List[Dict[str, Any]]:
        with self.session_lock:
            return self._session[-n:]

    # ── LAYER 2: LONG-TERM & SEMANTIC ─────────────────────────────────────────

    def extract_facts_llm(self, user_input: str, ai_response: str, connector=None) -> None:
        self._queue.put({
            "user_input": user_input,
            "ai_response": ai_response,
            "connector": connector or self._connector
        })

    def _worker_loop(self) -> None:
        while True:
            try:
                task = self._queue.get()
                if task is None: break
                
                user_input = task["user_input"]
                ai_response = task["ai_response"]
                connector = task["connector"]
                
                # 1. Distill Facts
                raw_json, _ = connector.send({
                    "system": MEMORY_EXTRACTION_PROMPT,
                    "user": f"User: {user_input}\nAI: {ai_response}",
                    "max_tokens": 500
                })
                
                try:
                    clean_json = raw_json.strip().replace("```json", "").replace("```", "").strip()
                    extracted = json.loads(clean_json)
                except Exception:
                    extracted = []

                for f in extracted:
                    self._process_fact(f, connector)

                # 2. Archival Logging
                self._log_to_file(user_input, ai_response)
                
                self._queue.task_done()
            except Exception as e:
                logger.warning(f"Memory worker error: {e}")
                time.sleep(1)

    def _process_fact(self, fact_obj: Dict, connector: AIConnector) -> None:
        category = fact_obj.get("category", "preference")
        entity = fact_obj.get("entity", "")
        fact_text = fact_obj.get("fact", "")
        
        if not entity or not fact_text: return
        
        # Deduplication
        existing = self.search_semantic_memory(entity, limit=2)
        if existing:
            merge_prompt = MEMORY_MERGE_PROMPT.format(
                new_fact=fact_text,
                entity=entity,
                existing_facts="\n".join(existing)
            )
            result_json, _ = connector.send({
                "system": merge_prompt,
                "user": "",
                "max_tokens": 80
            })
            try:
                action_obj = json.loads(result_json.strip())
                if action_obj.get("action") == "discard":
                    return
                if action_obj.get("action") == "update":
                    fact_text = action_obj.get("fact", fact_text)
            except Exception:
                pass  # If merge fails, insert anyway
            
        # Save to SQLite
        self._store.save_fact(category, fact_text, 1.0, "llm_distilled")
        
        # Save to Semantic
        if self.mem0:
            try:
                self.mem0.add(f"[{category}] {fact_text}", user_id="aria_user")
            except Exception:
                pass
            
        # Save to Sticky MEMORY.md
        if category in ["identity", "preference"]:
            self._update_sticky_file(category, fact_text)

    def search_semantic_memory(self, query: str, limit: int = 3) -> List[str]:
        if not self.mem0: return []
        try:
            results = self.mem0.search(query, user_id="aria_user", limit=limit)
            return [r["text"] for r in results] if results else []
        except Exception:
            return []

    def get_relevant_facts(self, current_input: str) -> List[Dict[str, Any]]:
        # Cache check (30s TTL)
        prefix = current_input[:50].lower()
        now = time.time()
        if prefix in self._fact_cache:
            timestamp, cached_res = self._fact_cache[prefix]
            if now - timestamp < 30:
                return cached_res

        relevant: List[Dict[str, Any]] = []
        # Semantic
        for mem in self.search_semantic_memory(current_input):
            relevant.append({"key": "semantic", "value": mem, "confidence": 0.9})
        # SQLite
        rows = self._store.get_facts_by_keywords(current_input)
        for row in rows:
            if len(relevant) >= 8: break
            relevant.append({"key": row["fact_key"], "value": row["fact_value"], "confidence": row["confidence"]})
            
        # Evict oldest if cache too large
        if len(self._fact_cache) >= CACHE_MAX_SIZE:
            oldest_key = min(self._fact_cache, key=lambda k: self._fact_cache[k][0])
            del self._fact_cache[oldest_key]
            
        self._fact_cache[prefix] = (now, relevant)
        return relevant

    # ── LAYER 3: FILE & ARCHIVAL ──────────────────────────────────────────────

    def _update_sticky_file(self, category: str, fact: str) -> None:
        if fact in self._sticky_content: return
        
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d")
        new_line = f"- [{timestamp}] [{category.upper()}] {fact}\n"
        
        with open(self.memory_file, "a", encoding="utf-8") as f:
            f.write(new_line)
            
        self._sticky_content += new_line

    def get_sticky_memory_content(self) -> str:
        return self._sticky_content

    def _log_to_file(self, user_input: str, ai_response: str) -> None:
        date_str = datetime.datetime.now().strftime("%Y-%m-%d")
        log_file = os.path.join(self.logs_dir, f"chat_{date_str}.md")
        
        time_str = datetime.datetime.now().strftime("%H:%M:%S")
        entry = f"### [{time_str}]\n**User**: {user_input}\n**ARIA**: {ai_response}\n\n"
        
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(entry)

    # ── BEHAVIOURAL PATTERNS ──────────────────────────────────────────────────

    def update_behavioural_patterns(self, user_input: str, analysis) -> None:
        patterns = self._store.get_behavioural_patterns()
        
        # Exponential Moving Averages for traits
        msg_len = len(user_input.split())
        prev_avg = float(patterns.get("avg_message_length") or msg_len)
        new_avg = round(prev_avg * 0.8 + msg_len * 0.2, 1)
        self._store.update_behavioural_pattern("avg_message_length", str(new_avg))
        
        self._store.update_behavioural_pattern("last_tone", analysis.tone)

    def get_behavioural_context(self) -> Dict[str, Any]:
        return self._store.get_behavioural_patterns()
