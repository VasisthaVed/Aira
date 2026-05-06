import os
import json
from pathlib import Path
from typing import Any
try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

ARIA_DIR = Path.home() / ".aria"
CONFIG_PATH = ARIA_DIR / "config.json"

DEFAULT_CONFIG = {
    "backend": "auto",
    "ollama_model": "llama3",
    "ollama_url": "http://localhost:11434",
    "gemini_model": "gemini-2.0-flash",
    "openai_model": "gpt-4o-mini",
    "openai_base_url": "https://api.openai.com/v1",
    "xai_model": "grok-2-latest",
    "xai_base_url": "https://api.x.ai/v1",
    "openai_reasoning_effort": None,
    "openai_thinking": False,
    "claude_model": "claude-3-5-sonnet-20240620",
    "openrouter_model": "meta-llama/llama-3.1-8b-instruct:free",
    "alignment_threshold": 0.6,
    "mem0_enabled": True,
    "mem0_llm_model": "llama3.2:1b",
    "show_intent_debug": True,
    "auto_open_browser": True,
    "auto_backup_db": True
}

class Config:
    def __init__(self):
        self._config = {}

    def load(self) -> None:
        # Load .env first if available
        if load_dotenv:
            load_dotenv()

        ARIA_DIR.mkdir(exist_ok=True)
        if not CONFIG_PATH.exists():
            self._config = DEFAULT_CONFIG.copy()
            self.save()
        else:
            try:
                with open(CONFIG_PATH, "r") as f:
                    data = json.load(f)
                # Merge defaults
                self._config = {**DEFAULT_CONFIG, **data}
            except Exception:
                self._config = DEFAULT_CONFIG.copy()

    def save(self) -> None:
        ARIA_DIR.mkdir(exist_ok=True)
        with open(CONFIG_PATH, "w") as f:
            json.dump(self._config, f, indent=4)

    def get(self, key: str, default: Any = None) -> Any:
        if not self._config:
            self.load()
        return self._config.get(key, default)

    def set(self, key: str, value: Any) -> None:
        if not self._config:
            self.load()
        self._config[key] = value
        self.save()
