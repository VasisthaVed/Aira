import datetime
from typing import Optional, List, Dict, Any
from aria.profile_store import ProfileStore

class ToolMemory:
    def __init__(self, profile_store: ProfileStore):
        self._store = profile_store

    def record(self, tool_name: str, query: str, was_useful: bool, goal_id: str = None, intent_type: str = None) -> None:
        now = datetime.datetime.now().isoformat()
        was_useful_int = 1 if was_useful else 0
        
        with self._store.lock:
            self._store._conn.execute(
                """INSERT INTO tool_memory (tool_name, query, was_useful, goal_id, intent_type, used_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (tool_name, query, was_useful_int, goal_id, intent_type, now)
            )
            self._store._conn.commit()

    def get_best_tool_for_intent(self, intent_type: str) -> Optional[str]:
        with self._store.lock:
            rows = self._store._conn.execute(
                """SELECT tool_name, COUNT(*) as use_count, SUM(was_useful) as useful_count
                   FROM tool_memory
                   WHERE intent_type=?
                   GROUP BY tool_name""",
                (intent_type,)
            ).fetchall()
            
            best_tool = None
            best_success_rate = -1.0
            
            for r in rows:
                use_count = r["use_count"]
                if use_count >= 3:
                    success_rate = r["useful_count"] / use_count
                    if success_rate > best_success_rate:
                        best_success_rate = success_rate
                        best_tool = r["tool_name"]
            
            return best_tool

    def get_tool_stats(self) -> List[Dict[str, Any]]:
        with self._store.lock:
            rows = self._store._conn.execute(
                """SELECT tool_name, COUNT(*) as use_count, SUM(was_useful) as useful_count
                   FROM tool_memory
                   GROUP BY tool_name
                   ORDER BY use_count DESC"""
            ).fetchall()
            
            stats = []
            for r in rows:
                use_count = r["use_count"]
                useful_count = r["useful_count"]
                success_rate = useful_count / use_count if use_count > 0 else 0.0
                stats.append({
                    "tool_name": r["tool_name"],
                    "use_count": use_count,
                    "useful_count": useful_count,
                    "success_rate": round(success_rate, 2)
                })
            return stats
