"""
ARIA — UI Logic
Handles all Gradio UI streaming, background tasks, and profile management.
Compatible with Gradio 6.x (messages format: list of dicts).
"""

import threading
import json
import time
import os
from typing import List, Dict, Any

from aria.core_engine import AriaEngine
from aria.config import Config

class UILogic:

    def __init__(self):
        self.engine = AriaEngine()
        self.store = self.engine.store
        self.memory = self.engine.memory
        self.last_response = ""

    def process_message_stream(
        self, user_input: str, history: List[Dict[str, Any]]
    ):
        if not user_input.strip():
            yield history, ""
            return

        history.append({"role": "user", "content": user_input})
        history.append({"role": "assistant", "content": "..."})
        yield history, ""

        for update in self.engine.process_message(user_input):
            status = update.get("status")
            
            if status in ["analysing", "context", "thinking", "aligning"]:
                history[-1]["content"] = f"*{update['message']}*"
                yield history, ""
            
            elif status == "streaming":
                history[-1]["content"] = update["full_text"]
                yield history, ""
            
            elif status == "alignment_low":
                mismatch_text = " · ".join(update["mismatches"][:3])
                history[-1]["content"] = (
                    update["full_text"]
                    + f"\n\n---\n⚠ **Low alignment ({update['score']})**: {mismatch_text}"
                    + "\n\n*Recalibrating...*"
                )
                yield history, ""
            
            elif status == "recalibrating":
                history[-1]["content"] = "*Recalibrating...*"
                yield history, ""
                
            elif status == "streaming_recal":
                history[-1]["content"] = update["full_text"] + "\n\n---\n↻ Recalibrating..."
                yield history, ""
                
            elif status == "recalibrated":
                history[-1]["content"] = update["full_text"] + f"\n\n---\n↻ Recalibrated ({update['score']})"
                yield history, ""
                
            elif status == "complete":
                self.last_response = update["full_text"]
                # Only add the aligned badge if not recalibrated (which has its own badge)
                if "alignment_score" in update and history[-1]["content"].find("Recalibrated") == -1:
                    history[-1]["content"] = update["full_text"] + f"\n\n---\n✓ Aligned ({update['alignment_score']})"
                yield history, ""

    def get_memory_html(self) -> str:
        facts = self.store.get_all_memory_facts()
        if not facts:
            return "<div style='color:#64748b;text-align:center;padding:20px;font-size:0.85rem;'>No semantic memories distilled yet. ARIA is listening...</div>"
        
        html = "<div class='memory-list' style='display:flex; flex-direction:column; gap:8px;'>"
        for f in facts[:15]:
            category = f.get("fact_key", "memory")
            val = f.get("fact_value") or f.get("value")
            html += f"""
            <div class="memory-item" style="font-size:0.85rem; line-height:1.4;">
                <span class="memory-tag">{category}</span>
                <span class="memory-text" style="color:#cbd5e1;">{val}</span>
            </div>
            """
        html += "</div>"
        return html

    def get_stats_html(self) -> str:
        profile = self.store.get_profile()
        sat     = profile.get("avg_satisfaction")
        sat_val = f"{sat:.2f}" if isinstance(sat, float) else "—"
        tokens  = profile.get("total_words_generated") or "0"
        convos  = profile.get("total_conversations") or 0

        stats_data = self.store.get_stats_data()
        align_val = stats_data.get("avg_alignment")
        align_str = f"{align_val}" if align_val else "—"
        
        # Privacy Ledger (Phase 3)
        local_c = self.engine.session_stats.get("local", 0)
        cloud_c = self.engine.session_stats.get("cloud", 0)

        return f"""
        <div class="stats-container">
            <div class="stat-card">
                <span class="stat-val">{convos}</span>
                <span class="stat-label">Exchanges</span>
            </div>
            <div class="stat-card">
                <span class="stat-val" style="background: linear-gradient(to bottom, #34d399, #059669); -webkit-background-clip: text; -webkit-text-fill-color: transparent;">{local_c}</span>
                <span class="stat-label">Local</span>
            </div>
            <div class="stat-card">
                <span class="stat-val" style="background: linear-gradient(to bottom, #60a5fa, #2563eb); -webkit-background-clip: text; -webkit-text-fill-color: transparent;">{cloud_c}</span>
                <span class="stat-label">Cloud</span>
            </div>
            <div class="stat-card">
                <span class="stat-val">{align_str}</span>
                <span class="stat-label">Align</span>
            </div>
        </div>
        """

    def get_profile_data(self):
        profile = self.store.get_profile()
        return (
            profile.get("name") or "",
            profile.get("preferred_response_length") or "short",
            profile.get("communication_style") or "casual",
            ", ".join(profile.get("top_topics") or []),
        )

    def save_profile_edits(self, name: str, length: str, style: str) -> str:
        if name.strip():
            self.store.set_identity("name", name.strip())
        self.store.update_preference("preferred_response_length", length)
        self.store.update_preference("communication_style", style)
        return "Profile saved."

    def calibrate_intent(self, correct_intent: str):
        try:
            with self.store.lock:
                last_id = self.store._conn.execute("SELECT id FROM conversation_history ORDER BY id DESC LIMIT 1").fetchone()
                if last_id:
                    self.store._conn.execute(
                        "UPDATE conversation_history SET intent_type = ? WHERE id = ?",
                        (correct_intent, last_id["id"])
                    )
                    self.store._conn.commit()
                    return f"✅ Calibrated to '{correct_intent}'."
            return "❌ No recent conversation found."
        except Exception as e:
            return f"❌ Calibration failed: {e}"

    def update_engine_settings(self, api_key: str, backend: str) -> str:
        key = api_key.strip() if api_key else ""
        changes = []
        detected_backend = backend  # start with what user picked in dropdown

        if key:
            # --- Smart key detection: identify provider from prefix ---
            if key.startswith("gsk_"):
                detected_backend = "openai"
                os.environ["OPENAI_API_KEY"] = key
                os.environ["GROQ_API_KEY"] = key
                self.engine.config.set("openai_base_url", "https://api.groq.com/openai/v1")
                self.engine.config.set("openai_model", "llama-3.3-70b-versatile")
                changes.append("API key (Groq auto-detected)")
            elif key.startswith("xai-"):
                detected_backend = "xai"
                os.environ["XAI_API_KEY"] = key
                changes.append("API key (xAI/Grok auto-detected)")
            elif key.startswith("AIza"):
                detected_backend = "gemini_free"
                os.environ["GEMINI_API_KEY"] = key
                self.engine.connector.api_key = key
                changes.append("API key (Gemini auto-detected)")
            elif key.startswith("sk-"):
                detected_backend = "openai"
                os.environ["OPENAI_API_KEY"] = key
                changes.append("API key (OpenAI/DeepSeek auto-detected)")
            else:
                # Unknown format - set to the env var matching current backend
                os.environ["OPENAI_API_KEY"] = key
                changes.append("API key")

            self.engine.connector.api_key = key

        if detected_backend and detected_backend != self.engine.connector.backend:
            self.engine.config.set("backend", detected_backend)
            self.engine.connector.switch_backend(detected_backend)
            changes.append(f"Backend → {detected_backend}")

        if changes:
            return f"✅ {', '.join(changes)}.", detected_backend
        return "No changes made.", detected_backend

    def get_status_text(self) -> str:
        backend = self.engine.connector.backend
        if backend == "auto":
            return "<div style='display:flex;align-items:center;color:#f59e0b;'><span class='pulse-indicator'></span><span style='color:#94a3b8;font-size:0.8rem;font-weight:600;letter-spacing:0.05em;'>SMART FALLBACK ACTIVE (AUTO)</span></div>"
        
        is_local = backend in ["ollama"]
        color = "#10b981" if is_local else "#3b82f6"
        label = "LOCAL ENGINE" if is_local else "CLOUD EXPERT"
        return f"<div style='display:flex;align-items:center;color:{color};'><span class='pulse-indicator'></span><span style='color:#94a3b8;font-size:0.8rem;font-weight:600;letter-spacing:0.05em;'>{label} ACTIVE ({backend.upper()})</span></div>"

