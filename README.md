> **Archived (2026-12-18).** Early one-day experiment, kept read-only for reference. Not maintained. Current work: [mcpflight](https://github.com/VasisthaVed/mcpflight) and [siftsec](https://github.com/VasisthaVed/siftsec).

ARIA

**Adaptive Reasoning & Intent Architecture**

*The intelligence layer between you and AI.*

![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License MIT](https://img.shields.io/badge/License-MIT-22c55e)
![Status](https://img.shields.io/badge/status-archived-lightgrey)
![Local First](https://img.shields.io/badge/Local--First-Privacy%20Native-06b6d4)

</div>

---

ARIA was an early experiment in a local-first personalization layer for LLM chats — analysing intent, routing between local and cloud models, and building profile-aware prompts. The description below reflects what was prototyped, not a production-tested product.

Most AI tools treat everyone the same. ARIA doesn't. It builds a persistent model of *you* — your communication style, your goals, your work context — and uses that to shape how the AI responds before you ever see a word.

---

## How It Works
![ARIA Flow](flow_work.png)
```
You  ──►  InputAnalyser  ──►  ModelRouter  ──►  PromptBuilder  ──►  AI
                │                   │                  │
          intent, tone,        local / cloud      3-layer system
          urgency, topics       selection           prompt with
                                                  your profile
                │                                      │
                ▼                                      ▼
          MemoryManager                         AlignmentEngine
          ─────────────                         ───────────────
          session (RAM)                         scores response
          facts (SQLite)                        before delivery
          sticky (MEMORY.md)                    escalates if low
                │
                ▼ (background, non-blocking)
          GoalEngine  ·  SessionAnnotator  ·  ToolMemory
```

**The loop:**
1. **Analyse** — Intent, tone, urgency, topics detected in `<10ms`. Falls back to ML classifier once you've had 20+ conversations.
2. **Route** — Picks the right brain. Simple questions go local (Ollama). Complex ones escalate to cloud. Complexity score bumps the tier.
3. **Calibrate** — Builds a 3-layer system prompt: your identity and goals, your behavioural patterns, relevant retrieved facts.
4. **Stream** — Sends the calibrated prompt, streams the response.
5. **Align** — Scores the response against your intent and tone before you see it. If alignment is low: shows a note, or escalates and retries with a correction hint.
6. **Remember** — Background thread extracts facts, tags goals, writes session annotations. None of this blocks your response.

---

## Quick Start

```bash
git clone https://github.com/VasisthaVed/Aira.git
cd Aira
pip install -r requirements.txt
```

### 1. Launch the Web UI (Recommended)
ARIA features a beautiful Cyber-Slate glassmorphism dashboard. Launch it, open the settings panel, and paste your API key. ARIA will automatically detect your provider based on the key prefix (e.g., `gsk_` for Groq, `xai-` for xAI).

```bash
python main.py ui
```

### 2. Or run in the CLI

```bash
# ARIA auto-detects providers based on the key prefix!
# gsk_* = Groq, xai-* = xAI, sk-* = OpenAI, AIza* = Gemini

export GROQ_API_KEY="gsk_your_key" 
# or export GEMINI_API_KEY="AIza_your_key"
python main.py chat

# Or run fully offline with Ollama
python main.py config set backend ollama
python main.py chat
```

---

## Commands

| Command | What it does |
|---|---|
| `python main.py chat` | Start a conversation |
| `python main.py ui` | Launch the Gradio web dashboard |
| `python main.py memory` | Show what ARIA has extracted and learned |
| `python main.py profile` | Show your ARIA profile (name, style, topics, satisfaction avg) |
| `python main.py stats` | Performance stats by intent type + alignment trend |
| `python main.py reset` | Wipe all data (keeps intent training labels) |
| `python main.py config show` | Show current config |
| `python main.py config set KEY VALUE` | Update a setting |
| `python main.py mcp` | Start MCP server for Cursor / Claude Desktop |

**In-chat commands:**

```
!intent task        # Correct the last detected intent to improve the classifier
quit / exit / bye   # End session
```

---

## Backends

| Backend | Type | How to enable |
|---|---|---|
| **Groq (Llama 3)** | Cloud — ultra-fast | Paste `gsk_...` key in UI |
| **xAI (Grok)** | Cloud | Paste `xai-...` key in UI |
| **Gemini 2.0 Flash** | Cloud | Paste `AIza...` key in UI |
| **OpenAI GPT-4o** | Cloud | Paste `sk-...` key in UI |
| **Ollama** | Local / offline | `python main.py config set backend ollama` |
| **Claude Sonnet** | Cloud | `ANTHROPIC_API_KEY` env var |
| **OpenRouter** | Cloud multi-model | `OPENROUTER_API_KEY` env var |

The model router picks the backend automatically. You can override with `--backend`:

```bash
python main.py chat --backend ollama
python main.py chat --backend gemini_free --key YOUR_KEY
```

---

## Configuration

Config lives at `~/.aria/config.json`. Defaults:

```json
{
  "backend": "auto",
  "gemini_model": "gemini-2.0-flash",
  "ollama_model": "llama3",
  "ollama_url": "http://localhost:11434",
  "openai_model": "gpt-4o-mini",
  "claude_model": "claude-3-5-sonnet-20240620",
  "openrouter_model": "meta-llama/llama-3.1-8b-instruct:free",
  "alignment_threshold": 0.6,
  "mem0_enabled": true
}
```

Change any value with:
```bash
python main.py config set alignment_threshold 0.7
python main.py config set ollama_model mistral
```

---

## Architecture

```
aria/
├── core_engine.py          # Main orchestration loop — the spine of ARIA
├── input_analyser.py       # Intent · tone · urgency · topic detection
│                           # Phase 1: rule-based, Phase 2: TF-IDF + LogReg (auto-trains after 20 convos)
├── model_router.py         # Intent + complexity score → backend tier (LOCAL / CLOUD_FAST / CLOUD_EXPERT)
├── prompt_builder.py       # 3-layer system prompt: core rules, profile, dynamic context
├── alignment_engine.py     # Scores response before delivery. Triggers escalation or ARIA Voice note.
├── memory_manager.py       # 3-layer memory: session (RAM), facts (SQLite FTS5), sticky (MEMORY.md)
├── profile_store.py        # SQLite: 10 tables, FTS5 virtual table, triggers, RLock thread safety
├── goal_engine.py          # Goal CRUD + atomic conversation tagging
├── tool_memory.py          # Records tool efficacy per intent (ready for web/code tools in v1.1)
├── session_annotator.py    # Background LLM call that distills each turn into structured notes
├── ai_connector.py         # Streaming adapters: Gemini, Ollama, Claude, OpenAI, OpenRouter
├── config.py               # JSON config with defaults and merge-on-load
├── app.py                  # Gradio web dashboard (glassmorphism, dark theme, streaming)
├── ui_logic.py             # Streaming bridge between core_engine and Gradio
├── ui_styles.py            # CSS theme
└── mcp_server.py           # FastMCP server: profile/memory resources + analyse/prompt/search tools
```

**Storage** (`~/.aria/`):

```
~/.aria/
├── profile.db          # SQLite — all persistent state (never committed)
├── config.json         # Your settings
├── intent_model.pkl    # Trained intent classifier (builds after 20+ convos)
└── intent_labels.jsonl # Training data export (survives reset)
```

```
MEMORY.md               # Human-readable sticky facts (identity + preferences)
logs/interactions/      # Daily markdown chat logs
```

---

## MCP Integration

ARIA exposes itself as an MCP server. Connect it to Cursor, Claude Desktop, or any MCP client:

```bash
python main.py mcp
```

**Resources:**
- `aria://profile` — your full profile + OCEAN personality scores
- `aria://memory/facts` — everything ARIA knows about you
- `aria://memory/patterns` — your behavioural patterns

**Tools:**
- `analyse_input(text)` — run ARIA's intent analysis on any text
- `build_calibrated_prompt(task)` — get a profile-tuned system prompt
- `search_memory(query)` — search semantic memory
- `add_memory(text)` — manually add a fact

---

## Tests

```bash
# Unit tests (no API key needed)
python -m pytest tests/ -v

# Full integration suite (mocks all AI calls, hits every layer)
python -m pytest tests/test_integration.py -v
```

Current status: **33/33 passing** across 9 suites:
- InputAnalyser (4 parametrized cases)
- ModelRouter (3 routing decisions)
- PromptBuilder (layer structure, name/goal injection)
- AlignmentEngine (scoring, bypass, preamble, satisfaction)
- ProfileStore (identity, prefs, FTS5, conversation count, reset)
- GoalEngine (lifecycle, progress, atomic tagging, summary)
- MemoryManager (session tracking, cache TTL, behavioural patterns)
- ToolMemory (efficacy tracking, best-tool selection)
- Full engine pipeline (4 prompt types end-to-end)

---

## Requirements

- **Python** 3.10+
- **OS** Windows, macOS, Linux
- **API Key** At least one of: Gemini (free) or Ollama running locally
- **Disk** ~50MB (SQLite + ChromaDB if Mem0 enabled)

---

## Roadmap

- [x] v0.1 — Rule-based intent analysis
- [x] v0.2 — TF-IDF + LogReg intent classifier (auto-trains from history)
- [x] v0.3 — 3-layer memory system
- [x] v0.4 — Alignment engine + recursive correction
- [x] v0.5 — Multi-backend routing (Gemini, Ollama, Claude, OpenAI, OpenRouter)
- [x] v0.6 — Gradio web dashboard
- [x] v0.7 — MCP server for IDE integration
- [x] v0.8 — SQLite FTS5, session annotation, goal engine, tool memory
- [x] **v1.0** — Full audit (29 issues resolved), integration test suite (33 tests), production config
- [ ] v1.1 — Web search + code execution tools (ToolMemory starts collecting real data)
- [ ] v1.2 — Conversation branching and undo
- [ ] v2.0 — Multi-user support

---

## Contributing

1. Fork the repo
2. Create a branch: `git checkout -b feature/your-feature`
3. Make your changes
4. Run the tests: `python -m pytest tests/ -v`
5. Open a Pull Request

Please ensure all 33 tests pass before submitting.

---

## License

[MIT](LICENSE) — Vasistha Ved, 2026
