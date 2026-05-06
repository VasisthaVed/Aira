"""
ARIA — Profile Store
SQLite-backed user profile, conversation history, preferences, topics.
DB lives at ~/.aria/profile.db
"""

import sqlite3
import json
import os
import datetime
import threading
from pathlib import Path
from typing import Optional, List, Dict, Any


ARIA_DIR = Path.home() / ".aria"
DB_PATH  = ARIA_DIR / "profile.db"


def _get_db() -> sqlite3.Connection:
    ARIA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS user_identity (
            key   TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS conversation_history (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp          TEXT    NOT NULL,
            user_input         TEXT    NOT NULL,
            aria_response      TEXT    NOT NULL,
            intent_type        TEXT,
            tone               TEXT,
            urgency            INTEGER,
            satisfaction_score REAL,
            alignment_score    REAL
        );

        CREATE TABLE IF NOT EXISTS preferences (
            key        TEXT PRIMARY KEY,
            value      TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS topic_history (
            topic     TEXT PRIMARY KEY,
            count     INTEGER DEFAULT 0,
            last_seen TEXT
        );
    """)

    conn.commit()


def _init_memory_tables(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS extracted_facts (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            fact_key   TEXT    NOT NULL,
            fact_value TEXT    NOT NULL,
            confidence REAL    DEFAULT 0.8,
            source     TEXT,
            created_at TEXT    NOT NULL
        );
        
        -- FTS for extracted_facts
        CREATE VIRTUAL TABLE IF NOT EXISTS extracted_facts_fts USING fts5(
            fact_key, fact_value, content='extracted_facts', content_rowid='id'
        );
        
        -- Triggers to keep FTS updated
        CREATE TRIGGER IF NOT EXISTS extracted_facts_ai AFTER INSERT ON extracted_facts BEGIN
            INSERT INTO extracted_facts_fts(rowid, fact_key, fact_value) VALUES (new.id, new.fact_key, new.fact_value);
        END;
        CREATE TRIGGER IF NOT EXISTS extracted_facts_ad AFTER DELETE ON extracted_facts BEGIN
            INSERT INTO extracted_facts_fts(extracted_facts_fts, rowid, fact_key, fact_value) VALUES('delete', old.id, old.fact_key, old.fact_value);
        END;
        CREATE TRIGGER IF NOT EXISTS extracted_facts_au AFTER UPDATE ON extracted_facts BEGIN
            INSERT INTO extracted_facts_fts(extracted_facts_fts, rowid, fact_key, fact_value) VALUES('delete', old.id, old.fact_key, old.fact_value);
            INSERT INTO extracted_facts_fts(rowid, fact_key, fact_value) VALUES (new.id, new.fact_key, new.fact_value);
        END;

        CREATE TABLE IF NOT EXISTS behavioural_patterns (
            pattern_key TEXT PRIMARY KEY,
            value       TEXT,
            updated_at  TEXT
        );

        CREATE TABLE IF NOT EXISTS goals (
            id              TEXT PRIMARY KEY,
            title           TEXT NOT NULL,
            type            TEXT NOT NULL,
            deadline        TEXT,
            progress        REAL DEFAULT 0.0,
            context_tags    TEXT DEFAULT '[]',
            created_at      TEXT NOT NULL,
            last_referenced TEXT,
            status          TEXT DEFAULT 'active'
        );

        CREATE TABLE IF NOT EXISTS goal_conversation_tags (
            conversation_id INTEGER REFERENCES conversation_history(id),
            goal_id         TEXT REFERENCES goals(id),
            progress_signal REAL,
            PRIMARY KEY (conversation_id, goal_id)
        );

        CREATE TABLE IF NOT EXISTS tool_memory (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            tool_name   TEXT NOT NULL,
            query       TEXT,
            was_useful  INTEGER DEFAULT 1,
            goal_id     TEXT,
            intent_type TEXT,
            used_at     TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS session_annotations (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id   INTEGER REFERENCES conversation_history(id),
            decisions         TEXT,
            new_user_facts    TEXT,
            goal_progress     TEXT,
            preferences_noted TEXT,
            created_at        TEXT NOT NULL
        );
    """)
    conn.commit()


class ProfileStore:

    def __init__(self):
        self.lock = threading.RLock()
        with self.lock:
            self._conn = _get_db()
            _init_db(self._conn)
            _init_memory_tables(self._conn)

    def init_memory_tables(self):
        """Re-run init in case of external call, though handled in __init__."""
        with self.lock:
            _init_memory_tables(self._conn)

    # ── PUBLIC API ────────────────────────────────────────────────────────────

    def get_profile(self) -> Dict[str, Any]:
        """Return a dict with everything ARIA knows about the user."""
        with self.lock:
            id_rows = self._conn.execute(
                "SELECT key, value FROM user_identity"
            ).fetchall() or []
            identity = {row["key"]: row["value"] for row in id_rows}
            
            pref_rows = self._conn.execute(
                "SELECT key, value FROM preferences"
            ).fetchall() or []
            prefs = {row["key"]: row["value"] for row in pref_rows}

            top_topics = [
                row["topic"] for row in self._conn.execute(
                    "SELECT topic FROM topic_history ORDER BY count DESC LIMIT 5"
                ).fetchall()
            ]

            total_convos = self._conn.execute(
                "SELECT COUNT(*) as n FROM conversation_history"
            ).fetchone()["n"]

            avg_sat = self._conn.execute(
                "SELECT AVG(satisfaction_score) as a FROM conversation_history "
                "WHERE satisfaction_score IS NOT NULL"
            ).fetchone()["a"]

        return {
            "name":                    identity.get("name"),
            "preferred_response_length": prefs.get("preferred_response_length"),
            "communication_style":     prefs.get("communication_style"),
            "active_hours":            prefs.get("active_hours"),
            "top_topics":              top_topics,
            "total_conversations":     total_convos,
            "avg_satisfaction":        round(avg_sat, 2) if avg_sat else None,
            **{k: v for k, v in identity.items() if k != "name"},
        }

    def save_conversation(
        self,
        user_input: str,
        aria_response: str,
        analysis_result,
        satisfaction_score: Optional[float] = None,
        alignment_score: Optional[float] = None,
    ):
        """Save one exchange and update topic counts."""
        now = datetime.datetime.now().isoformat()
        with self.lock:
            self._conn.execute(
                """INSERT INTO conversation_history
                   (timestamp, user_input, aria_response,
                    intent_type, tone, urgency, satisfaction_score,
                    alignment_score)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    now,
                    user_input,
                    aria_response,
                    analysis_result.intent_type,
                    analysis_result.tone,
                    analysis_result.urgency,
                    satisfaction_score,
                    alignment_score,
                ),
            )
            # update topic counts
            for topic in analysis_result.context_topics:
                self._conn.execute(
                    """INSERT INTO topic_history (topic, count, last_seen)
                       VALUES (?, 1, ?)
                       ON CONFLICT(topic) DO UPDATE SET
                         count    = count + 1,
                         last_seen = excluded.last_seen""",
                    (topic, now),
                )
            self._conn.commit()

    def update_preference(self, key: str, value: str):
        now = datetime.datetime.now().isoformat()
        with self.lock:
            self._conn.execute(
                """INSERT INTO preferences (key, value, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET
                     value      = excluded.value,
                     updated_at = excluded.updated_at""",
                (key, value, now),
            )
            self._conn.commit()

    def get_preference(self, key: str) -> Optional[str]:
        with self.lock:
            row = self._conn.execute(
                "SELECT value FROM preferences WHERE key=?", (key,)
            ).fetchone()
            return row["value"] if row else None

    def set_identity(self, key: str, value: str):
        with self.lock:
            self._conn.execute(
                """INSERT INTO user_identity (key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (key, value),
            )
            self._conn.commit()

    # ── MEMORY SPECIFIC METHODS ───────────────────────────────────────────────

    def get_facts_by_keywords(self, text: str) -> List[Dict[str, Any]]:
        import re
        words = set(re.findall(r"\b\w{3,}\b", text.lower()))
        if not words: return []
        
        query_str = " OR ".join(f"\"{w}\"" for w in words)
        
        with self.lock:
            try:
                rows = self._conn.execute(
                    """SELECT e.fact_key, e.fact_value, e.confidence 
                       FROM extracted_facts_fts f
                       JOIN extracted_facts e ON f.rowid = e.id
                       WHERE extracted_facts_fts MATCH ?
                       ORDER BY rank LIMIT 20""",
                    (query_str,)
                ).fetchall()
                return [dict(r) for r in rows]
            except Exception:
                # Fallback to simple LIKE if FTS fails
                where_clauses = " OR ".join(["(fact_key LIKE ? OR fact_value LIKE ?)"] * len(words))
                params = []
                for w in words:
                    params.extend([f"%{w}%", f"%{w}%"])
                
                rows = self._conn.execute(
                    f"SELECT fact_key, fact_value, confidence FROM extracted_facts WHERE {where_clauses} LIMIT 20",
                    tuple(params)
                ).fetchall()
                return [dict(r) for r in rows]

    def save_fact(self, key: str, value: str, confidence: float, source: str):
        now = datetime.datetime.now().isoformat()
        with self.lock:
            # Check for existing
            existing = self._conn.execute(
                "SELECT id FROM extracted_facts WHERE fact_key=? AND fact_value=?",
                (key, value),
            ).fetchone()
            if existing: return
            
            self._conn.execute(
                """INSERT INTO extracted_facts
                   (fact_key, fact_value, confidence, source, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (key, value, confidence, source, now),
            )
            
            if key == "name":
                self._conn.execute(
                    "INSERT INTO user_identity (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    ("name", value.title())
                )
            self._conn.commit()

    def update_behavioural_pattern(self, key: str, value: str):
        now = datetime.datetime.now().isoformat()
        with self.lock:
            self._conn.execute(
                """INSERT INTO behavioural_patterns (pattern_key, value, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(pattern_key) DO UPDATE SET
                     value      = excluded.value,
                     updated_at = excluded.updated_at""",
                (key, value, now),
            )
            self._conn.commit()

    def get_behavioural_patterns(self) -> Dict[str, str]:
        with self.lock:
            rows = self._conn.execute(
                "SELECT pattern_key, value FROM behavioural_patterns"
            ).fetchall()
            return {r["pattern_key"]: r["value"] for r in rows}

    def get_all_memory_facts(self) -> List[Dict[str, Any]]:
        with self.lock:
            rows = self._conn.execute(
                "SELECT fact_key, fact_value, confidence, created_at "
                "FROM extracted_facts ORDER BY created_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    # ── CONVERSATION HISTORY ──────────────────────────────────────────────────

    def get_recent_context(self, n: int = 5) -> List[Dict[str, str]]:
        """Return last n exchanges as a list of dicts."""
        with self.lock:
            rows = self._conn.execute(
                """SELECT user_input, aria_response, intent_type, tone
                   FROM conversation_history
                   ORDER BY id DESC LIMIT ?""",
                (n,),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def infer_preferences(self):
        """
        Run after every 5 conversations.
        Analyses history to infer preferred length, style, active hours.
        """
        with self.lock:
            # preferred response length — most common length_target proxy via intent
            length_map = {
                "quick_answer": "short",
                "ideas":        "short",
                "task":         "medium",
                "conversation": "short",
                "deep_help":    "long",
            }
            rows = self._conn.execute(
                "SELECT intent_type FROM conversation_history ORDER BY id DESC LIMIT 30"
            ).fetchall()
            if rows:
                lengths = [length_map.get(r["intent_type"], "short") for r in rows]
                preferred_length = max(set(lengths), key=lengths.count)
                # self.update_preference uses a lock, but we are already in one
                # so we do it directly to avoid deadlock
                now = datetime.datetime.now().isoformat()
                self._conn.execute(
                    """INSERT INTO preferences (key, value, updated_at)
                       VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET
                       value = excluded.value, updated_at = excluded.updated_at""",
                    ("preferred_response_length", preferred_length, now),
                )

            # communication style — most common tone
            tone_rows = self._conn.execute(
                "SELECT tone FROM conversation_history "
                "WHERE tone IS NOT NULL ORDER BY id DESC LIMIT 30"
            ).fetchall()
            if tone_rows:
                tones = [r["tone"] for r in tone_rows]
                preferred_tone = max(set(tones), key=tones.count)
                now = datetime.datetime.now().isoformat()
                self._conn.execute(
                    """INSERT INTO preferences (key, value, updated_at)
                       VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET
                       value = excluded.value, updated_at = excluded.updated_at""",
                    ("communication_style", preferred_tone, now),
                )

            # active hours — most common hour
            ts_rows = self._conn.execute(
                "SELECT timestamp FROM conversation_history ORDER BY id DESC LIMIT 50"
            ).fetchall()
            if ts_rows:
                hours = []
                for r in ts_rows:
                    try:
                        h = datetime.datetime.fromisoformat(r["timestamp"]).hour
                        hours.append(h)
                    except Exception:
                        pass
                if hours:
                    active_hour = max(set(hours), key=hours.count)
                    now = datetime.datetime.now().isoformat()
                    self._conn.execute(
                        """INSERT INTO preferences (key, value, updated_at)
                           VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET
                           value = excluded.value, updated_at = excluded.updated_at""",
                        ("active_hours", str(active_hour), now),
                    )
            self._conn.commit()

    def get_conversation_count(self) -> int:
        with self.lock:
            return self._conn.execute(
                "SELECT COUNT(*) as n FROM conversation_history"
            ).fetchone()["n"]

    def add_token_stats(self, response_text: str):
        """Track estimated interaction volume (vocab density) for v5 dashboard."""
        words = len(response_text.split())
        now   = datetime.datetime.now().isoformat()
        with self.lock:
            self._conn.execute(
                """INSERT INTO preferences (key, value, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET
                     value = CAST(value AS INTEGER) + ?,
                     updated_at = excluded.updated_at""",
                ("total_words_generated", str(words), now, words),
            )
            self._conn.commit()

    def reset(self):
        """Wipe all data. Fresh start."""
        with self.lock:
            self._conn.executescript("""
                DELETE FROM user_identity;
                DELETE FROM conversation_history;
                DELETE FROM preferences;
                DELETE FROM topic_history;
                DELETE FROM extracted_facts;
                DELETE FROM behavioural_patterns;
                DELETE FROM goals;
                DELETE FROM goal_conversation_tags;
                DELETE FROM tool_memory;
                DELETE FROM session_annotations;
            """)
            self._conn.commit()

    def get_stats_data(self) -> Dict[str, Any]:
        """Fetch statistics data thread-safely."""
        with self.lock:
            intent_stats = self._conn.execute("""
                SELECT intent_type, AVG(satisfaction_score) as avg_sat, COUNT(*) as count
                FROM conversation_history
                WHERE satisfaction_score IS NOT NULL
                GROUP BY intent_type
                ORDER BY avg_sat DESC
            """).fetchall()
            
            recent_sat = self._conn.execute("""
                SELECT satisfaction_score FROM conversation_history
                WHERE satisfaction_score IS NOT NULL
                ORDER BY id DESC LIMIT 10
            """).fetchall()

            avg_alignment = self._conn.execute("""
                SELECT AVG(alignment_score) as avg_align
                FROM conversation_history
                WHERE alignment_score IS NOT NULL
            """).fetchone()
            
            return {
                "intent_stats": [dict(r) for r in intent_stats],
                "recent_sat": [r["satisfaction_score"] for r in recent_sat],
                "avg_alignment": round(avg_alignment["avg_align"], 2) if avg_alignment and avg_alignment["avg_align"] else None,
            }

    def auto_backup(self):
        """Create a safety copy of the database."""
        import shutil
        backup_path = DB_PATH.with_suffix(".db.bak")
        with self.lock:
            shutil.copy2(str(DB_PATH), str(backup_path))
        return backup_path

    def export_intent_labels(self):
        """Save intent training data to a separate file to survive resets."""
        labels_path = ARIA_DIR / "intent_labels.jsonl"
        with self.lock:
            rows = self._conn.execute(
                "SELECT user_input, intent_type FROM conversation_history WHERE intent_type IS NOT NULL"
            ).fetchall()
            if not rows:
                return
                
            with open(labels_path, "w", encoding="utf-8") as f:
                for row in rows:
                    f.write(json.dumps({"text": row["user_input"], "label": row["intent_type"]}) + "\n")

    def import_intent_labels(self):
        """Restore intent training data after a reset."""
        labels_path = ARIA_DIR / "intent_labels.jsonl"
        if not labels_path.exists():
            return []
            
        data = []
        with open(labels_path, "r", encoding="utf-8") as f:
            for line in f:
                data.append(json.loads(line))
        return data

    def close(self):
        with self.lock:
            self._conn.close()
