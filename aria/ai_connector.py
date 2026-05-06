"""
ARIA — AI Connector
Routes prompts to AI backends. Currently supports:
Gemini, Ollama, Claude, OpenAI, and OpenRouter.
"""

import os
import json
import logging
from typing import Dict, Any, Optional
from aria.config import Config

logger = logging.getLogger("aria.ai_connector")


class AIConnector:

    def __init__(self, backend: str = "gemini_free", api_key: str = None, config: Optional[Config] = None):
        self.config = config or Config()
        self.config.load()
        self.backend = backend or self.config.get("backend", "gemini_free")
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")

    def switch_backend(self, backend: str):
        """Dynamic switch for the Model Router."""
        self.backend = backend

    def send(self, prompt_package: Dict[str, Any]) -> tuple[str, Dict[str, Any]]:
        full_text = ""
        stats = {"tokens": 0}
        
        for chunk in self.send_stream(prompt_package):
            if isinstance(chunk, dict):
                stats.update(chunk)
            else:
                # Filter out system warnings/badges from the final string
                if not chunk.startswith("[!]") and not chunk.startswith("[dim red]"):
                    full_text += chunk
        
        return full_text, stats

    def send_stream(self, prompt_package: Dict[str, Any]):
        # Auto-detect provider if key is provided and backend is 'auto'
        key = self.api_key or os.environ.get("GROQ_API_KEY") or os.environ.get("OPENAI_API_KEY") or os.environ.get("GEMINI_API_KEY") or os.environ.get("XAI_API_KEY")
        
        if self.backend == "auto" and key:
            # We don't permanently switch self.backend yet, 
            # we just prefer the detected one in the auto loop.
            pass

        logger.info(f"Connecting to backend: {self.backend}")
        
        # If auto, try providers in order of preference
        if self.backend == "auto":
            # Priority: Detected key provider first, then others
            backends_to_try = ["xai", "openai", "claude", "gemini_free", "ollama"]
            if key:
                if key.startswith("gsk_"): backends_to_try.insert(0, "openai")
                elif key.startswith("xai-"): backends_to_try.insert(0, "xai")
                elif key.startswith("AIza"): backends_to_try.insert(0, "gemini_free")
            
            # Deduplicate while preserving order
            backends_to_try = list(dict.fromkeys(backends_to_try))
            for b in backends_to_try:
                logger.info(f"Auto-fallback: trying {b}...")
                try:
                    # Temporary switch for this call
                    original = self.backend
                    self.backend = b
                    # We need to yield from a helper to catch exceptions per-backend
                    has_content = False
                    for chunk in self._route_to_backend(prompt_package):
                        if isinstance(chunk, str) and chunk.strip():
                            has_content = True
                        yield chunk
                    
                    if has_content:
                        self.backend = "auto" # Reset for next call
                        return 
                except Exception as e:
                    logger.warning(f"Auto-fallback: {b} failed: {e}")
                    continue
                finally:
                    self.backend = "auto"

        # Regular single-backend path
        try:
            yield from self._route_to_backend(prompt_package)
        except Exception as e:
            if self.backend != "gemini_free":
                yield f"\n[dim red]  * Backend crash: {e}. Falling back to Gemini...[/dim red]\n"
                yield from self._stream_gemini(prompt_package)
            else:
                yield f"[!] Critical error: {e}"
                yield {"tokens": 0}

    def _route_to_backend(self, prompt_package: Dict[str, Any]):
        """Internal router to specific streaming methods."""
        if self.backend == "gemini_free":
            yield from self._stream_gemini(prompt_package)
        elif self.backend == "ollama":
            yield from self._stream_ollama(prompt_package)
        elif self.backend == "claude":
            yield from self._stream_claude(prompt_package)
        elif self.backend == "openai":
            yield from self._stream_openai(prompt_package)
        elif self.backend == "xai":
            yield from self._stream_openai(prompt_package)
        elif self.backend == "openrouter":
            yield from self._stream_openrouter(prompt_package)
        else:
            yield f"[!] Unknown backend: {self.backend}"
            yield {"tokens": 0}

    # ── GEMINI FREE ───────────────────────────────────────────────────────────

    def _stream_gemini(self, pkg: Dict[str, Any]):
        stats = {"tokens": 0}
        api_key = self.api_key or os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("No API key found for Gemini.")
            
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            config = types.GenerateContentConfig(
                system_instruction=pkg["system"],
                max_output_tokens=pkg["max_tokens"],
                temperature=0.7,
            )

            response = client.models.generate_content(
                model=self.config.get("gemini_model", "gemini-2.0-flash"),
                contents=pkg["user"],
                config=config,
            )
            
            for chunk in response:
                if chunk.text:
                    yield chunk.text
            
            try:
                stats["tokens"] = response.usage_metadata.total_token_count
            except Exception:
                pass
            yield stats

        except Exception as e:
            yield f"[!] Gemini failed: {e}"
            yield stats

    # ── OLLAMA ────────────────────────────────────────────────────────────────

    def _stream_ollama(self, pkg: Dict[str, Any]):
        import urllib.request
        import urllib.error
        
        stats = {"tokens": 0}
        url = self.config.get("ollama_url", "http://localhost:11434") + "/api/generate"
        model = self.config.get("ollama_model", "llama3")
        
        data = {
            "model": model,
            "system": pkg.get("system", ""),
            "prompt": pkg.get("user", ""),
            "stream": True
        }
        
        req = urllib.request.Request(
            url, 
            data=json.dumps(data).encode("utf-8"), 
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                for line in response:
                    if line:
                        chunk = json.loads(line.decode("utf-8"))
                        text = chunk.get("response", "")
                        if text:
                            yield text
                        if chunk.get("done"):
                            stats["tokens"] = chunk.get("eval_count", 0)
                            
            yield stats
        except Exception as e:
            yield f"[!] Ollama failed: {e}"
            yield stats

    # ── CLAUDE (Anthropic) ────────────────────────────────────────────────────

    def _stream_claude(self, pkg: Dict[str, Any]):
        stats = {"tokens": 0}
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise ValueError("ANTHROPIC_API_KEY not found.")
        
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=key)
            with client.messages.stream(
                model=self.config.get("claude_model"),
                max_tokens=pkg.get("max_tokens", 1000),
                system=pkg.get("system", ""),
                messages=[
                    {"role": "user", "content": pkg.get("user", "")}
                ]
            ) as stream:
                for text in stream.text_stream:
                    yield text
                
                # Get final message for stats
                msg = stream.get_final_message()
                stats["tokens"] = msg.usage.output_tokens
            
            yield stats
            
        except ImportError:
            yield "[!] anthropic not installed."
            yield stats
        except Exception as e:
            yield f"[!] Claude failed: {e}"
            yield stats

    # ── OPENAI ────────────────────────────────────────────────────────────────

    def _stream_openai(self, pkg: Dict[str, Any]):
        stats = {"tokens": 0}
        
        # Determine key, model, and base_url based on backend
        if self.backend == "xai":
            key = os.environ.get("XAI_API_KEY") or self.api_key
            model = self.config.get("xai_model", "grok-2-latest")
            base_url = self.config.get("xai_base_url", "https://api.x.ai/v1")
        else:
            key = os.environ.get("GROQ_API_KEY") or os.environ.get("OPENAI_API_KEY") or self.api_key
            model = self.config.get("openai_model")
            base_url = self.config.get("openai_base_url", "https://api.openai.com/v1")
            
            # Auto-fix for Groq keys
            if key and key.startswith("gsk_") and "openai.com" in base_url:
                base_url = "https://api.groq.com/openai/v1"
                model = "llama-3.3-70b-versatile"

        if not key:
            raise ValueError(f"{self.backend.upper()}_API_KEY not found.")
        
        try:
            import openai
            logger.info(f"{self.backend.upper()} Client Base URL: {base_url}")
            client = openai.OpenAI(
                api_key=key,
                base_url=base_url
            )
            # DeepSeek V4 / OpenAI O1 / Grok Support
            reasoning_effort = self.config.get("openai_reasoning_effort")
            thinking_enabled = self.config.get("openai_thinking", False)
            
            kwargs = {
                "model": model,
                "messages": [
                    {"role": "system", "content": pkg.get("system", "")},
                    {"role": "user", "content": pkg.get("user", "")}
                ],
                "max_tokens": pkg.get("max_tokens", 1000),
                "stream": True,
                "stream_options": {"include_usage": True},
            }
            
            if reasoning_effort:
                kwargs["reasoning_effort"] = reasoning_effort
            
            if thinking_enabled:
                kwargs["extra_body"] = {"thinking": {"type": "enabled"}}

            response = client.chat.completions.create(**kwargs)
            
            full_text = ""
            last_chunk = None
            for chunk in response:
                last_chunk = chunk
                if chunk.choices and chunk.choices[0].delta.content:
                    text = chunk.choices[0].delta.content
                    full_text += text
                    yield text
            
            # Extract accurate token count from the final chunk's usage field
            if last_chunk and hasattr(last_chunk, "usage") and last_chunk.usage:
                stats["tokens"] = last_chunk.usage.total_tokens
            else:
                stats["tokens"] = len(full_text.split())  # fallback estimate
            yield stats
            
        except ImportError:
            yield "[!] openai not installed."
            yield stats
        except Exception as e:
            yield f"[!] OpenAI failed: {e}"
            yield stats

    # ── OPENROUTER ────────────────────────────────────────────────────────────

    def _stream_openrouter(self, pkg: Dict[str, Any]):
        stats = {"tokens": 0}
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise ValueError("OPENROUTER_API_KEY not found.")
            
        try:
            import requests
            url = "https://openrouter.ai/api/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/vasishtaved/aria", 
                "X-Title": "ARIA", 
            }
            
            data = {
                "model": self.config.get("openrouter_model"),
                "messages": [
                    {"role": "system", "content": pkg.get("system", "")},
                    {"role": "user", "content": pkg.get("user", "")}
                ],
                "max_tokens": pkg.get("max_tokens", 1000),
                "stream": True
            }
            
            response = requests.post(url, headers=headers, data=json.dumps(data), timeout=30, stream=True)
            response.raise_for_status()
            
            for line in response.iter_lines():
                if line:
                    line_str = line.decode("utf-8")
                    if line_str.startswith("data: "):
                        data_content = line_str[6:]
                        if data_content == "[DONE]":
                            break
                        chunk = json.loads(data_content)
                        if chunk["choices"] and chunk["choices"][0]["delta"].get("content"):
                            yield chunk["choices"][0]["delta"]["content"]
            
            yield stats
            
        except ImportError:
            yield "[!] requests not installed."
            yield stats
        except Exception as e:
            yield f"[!] OpenRouter failed: {e}"
            yield stats
