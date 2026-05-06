import json
import datetime
import logging
from typing import List, Dict, Any
from aria.profile_store import ProfileStore
from aria.ai_connector import AIConnector
from aria.goal_engine import Goal

logger = logging.getLogger("aria.session_annotator")

SESSION_ANNOTATION_PROMPT = """
You are ARIA's Session Recorder. Analyse this conversation exchange.
Return ONLY valid JSON:
{
  "decisions": "key decisions made (1 sentence or null)",
  "new_user_facts": ["fact1", "fact2"],
  "goal_progress": {"goal_title": "progress signal description"},
  "preferences_noted": "any explicit preferences or constraints (1 sentence or null)"
}
Rules:
- new_user_facts: only facts the user shared about themselves
- goal_progress: only if a goal was clearly progressed
- Return {} fields as null if nothing to record
- No hallucination. If nothing notable, return all nulls.
"""

class SessionAnnotator:
    def __init__(self, profile_store: ProfileStore, connector: AIConnector):
        self._store = profile_store
        self._connector = connector

    def write(self, conversation_id: int, user_input: str, response: str, active_goals: List[Goal]) -> None:
        try:
            goal_titles = ", ".join([g.title for g in active_goals]) if active_goals else "None"
            prompt_context = f"Active Goals: {goal_titles}\n\nUser: {user_input}\nARIA: {response}"
            
            raw_json, _ = self._connector.send({
                "system": SESSION_ANNOTATION_PROMPT,
                "user": prompt_context,
                "max_tokens": 200
            })
            if not raw_json or not raw_json.strip():
                logger.warning("Empty response from annotator LLM. Skipping turn.")
                return

            clean_json = raw_json.strip().replace("```json", "").replace("```", "").strip()
            try:
                data = json.loads(clean_json)
            except json.JSONDecodeError:
                logger.warning(f"Malformed JSON from annotator: {clean_json[:100]}...")
                return
            
            now = datetime.datetime.now().isoformat()
            
            # Serialize fields carefully
            decisions = data.get("decisions")
            new_user_facts = json.dumps(data.get("new_user_facts") or [])
            goal_progress = json.dumps(data.get("goal_progress") or {})
            preferences_noted = data.get("preferences_noted")
            
            with self._store.lock:
                self._store._conn.execute(
                    """INSERT INTO session_annotations 
                       (conversation_id, decisions, new_user_facts, goal_progress, preferences_noted, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (conversation_id, decisions, new_user_facts, goal_progress, preferences_noted, now)
                )
                self._store._conn.commit()
                
        except Exception as e:
            logger.warning(f"Error writing session annotation: {e}")

    def get_recent_annotations(self, n: int = 5) -> List[Dict[str, Any]]:
        with self._store.lock:
            rows = self._store._conn.execute(
                """SELECT * FROM session_annotations 
                   ORDER BY created_at DESC LIMIT ?""",
                (n,)
            ).fetchall()
            return [dict(r) for r in rows]
