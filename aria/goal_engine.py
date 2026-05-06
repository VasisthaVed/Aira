import datetime
import json
import uuid
from dataclasses import dataclass
from typing import List, Optional
from aria.profile_store import ProfileStore

@dataclass
class Goal:
    id: str
    title: str
    type: str        # project | learning | habit | personal
    deadline: Optional[str]
    progress: float  # 0.0-1.0
    context_tags: List[str]
    created_at: str
    last_referenced: str
    status: str      # active | paused | completed

class GoalEngine:
    def __init__(self, profile_store: ProfileStore):
        self._store = profile_store

    def add_goal(self, title: str, type: str, deadline: str = None, tags: List[str] = None) -> Goal:
        goal_id = str(uuid.uuid4())
        now = datetime.datetime.now().isoformat()
        tags = tags or []
        
        with self._store.lock:
            self._store._conn.execute(
                """INSERT INTO goals (id, title, type, deadline, progress, context_tags, created_at, last_referenced, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (goal_id, title, type, deadline, 0.0, json.dumps(tags), now, now, 'active')
            )
            self._store._conn.commit()
            
        return Goal(
            id=goal_id, title=title, type=type, deadline=deadline, progress=0.0,
            context_tags=tags, created_at=now, last_referenced=now, status='active'
        )

    def get_active_goals(self) -> List[Goal]:
        with self._store.lock:
            rows = self._store._conn.execute(
                "SELECT * FROM goals WHERE status='active' ORDER BY last_referenced DESC"
            ).fetchall()
            
            goals = []
            for r in rows:
                tags = json.loads(r["context_tags"]) if r["context_tags"] else []
                goals.append(Goal(
                    id=r["id"], title=r["title"], type=r["type"], deadline=r["deadline"],
                    progress=r["progress"], context_tags=tags, created_at=r["created_at"],
                    last_referenced=r["last_referenced"], status=r["status"]
                ))
            return goals

    def update_progress(self, goal_id: str, delta: float) -> None:
        now = datetime.datetime.now().isoformat()
        with self._store.lock:
            row = self._store._conn.execute("SELECT progress FROM goals WHERE id=?", (goal_id,)).fetchone()
            if not row:
                return
            new_progress = max(0.0, min(1.0, row["progress"] + delta))
            
            self._store._conn.execute(
                "UPDATE goals SET progress=?, last_referenced=? WHERE id=?",
                (new_progress, now, goal_id)
            )
            self._store._conn.commit()

    def tag_conversation(self, conversation_id: int, user_input: str, response: str) -> List[str]:
        """Tag a conversation with matching active goals atomically under a single lock."""
        text = (user_input + " " + response).lower()
        matched_goal_ids = []

        with self._store.lock:
            # Fetch goals and tag in one atomic transaction
            rows = self._store._conn.execute(
                "SELECT id, context_tags FROM goals WHERE status='active'"
            ).fetchall()

            for r in rows:
                try:
                    tags = json.loads(r["context_tags"]) if r["context_tags"] else []
                except Exception:
                    tags = []
                if any(tag.lower() in text for tag in tags):
                    matched_goal_ids.append(r["id"])
                    self._store._conn.execute(
                        """INSERT OR IGNORE INTO goal_conversation_tags (conversation_id, goal_id, progress_signal)
                           VALUES (?, ?, ?)""",
                        (conversation_id, r["id"], 0.0)
                    )
            if matched_goal_ids:
                self._store._conn.commit()

        return matched_goal_ids

    def get_goals_summary_for_prompt(self) -> str:
        active_goals = self.get_active_goals()
        if not active_goals:
            return ""
            
        summaries = []
        for g in active_goals[:3]: # Limit to top 3
            progress_pct = int(g.progress * 100)
            summaries.append(f"{g.title} ({progress_pct}%)")
            
        res = "Active goals: " + ", ".join(summaries)
        return res[:150]

    def complete_goal(self, goal_id: str) -> None:
        self._update_status(goal_id, 'completed')

    def pause_goal(self, goal_id: str) -> None:
        self._update_status(goal_id, 'paused')
        
    def _update_status(self, goal_id: str, status: str) -> None:
        now = datetime.datetime.now().isoformat()
        with self._store.lock:
            self._store._conn.execute(
                "UPDATE goals SET status=?, last_referenced=? WHERE id=?",
                (status, now, goal_id)
            )
            self._store._conn.commit()
