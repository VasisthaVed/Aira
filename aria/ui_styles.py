import gradio as gr

# ── CYBER-SLATE PREMIUM V3 THEME ──────────────────────────────────────────────
ARIA_THEME = gr.themes.Soft(
    primary_hue="cyan",
    secondary_hue="blue",
    neutral_hue="slate",
    font=[gr.themes.GoogleFont("Inter"), "ui-sans-serif", "system-ui", "sans-serif"],
).set(
    body_background_fill="#020617",
    body_background_fill_dark="#020617",
    block_background_fill="rgba(15, 23, 42, 0.4)",
    block_background_fill_dark="rgba(15, 23, 42, 0.4)",
    block_border_width="1px",
    block_border_color="rgba(255, 255, 255, 0.05)",
    block_border_color_dark="rgba(255, 255, 255, 0.05)",
    block_radius="16px",
    block_title_text_color="#f8fafc",
    block_title_text_color_dark="#f8fafc",
    block_label_text_color="#94a3b8",
    block_label_margin="0 0 8px 0",
    button_primary_background_fill="linear-gradient(to right, #0ea5e9, #3b82f6)",
    button_primary_background_fill_dark="linear-gradient(to right, #0ea5e9, #3b82f6)",
    button_primary_text_color="#ffffff",
    button_primary_border_color="transparent",
    button_secondary_background_fill="rgba(255, 255, 255, 0.05)",
    button_secondary_background_fill_dark="rgba(255, 255, 255, 0.05)",
    button_secondary_border_color="rgba(255, 255, 255, 0.1)",
    button_border_width="1px",
    input_background_fill="rgba(0, 0, 0, 0.2)",
    input_background_fill_dark="rgba(0, 0, 0, 0.2)",
    input_border_color="rgba(255, 255, 255, 0.1)",
    input_border_color_focus="#38bdf8",
    input_padding="12px",
    shadow_drop="0 10px 40px -10px rgba(0,0,0,0.5)",
)

# ── ADVANCED CYBER-CSS ────────────────────────────────────────────────────────
ARIA_CSS = """
/* 🌌 DEEP SPACE BACKGROUND */
body {
    background: radial-gradient(circle at top right, #0f172a 0%, #020617 50%, #000000 100%) !important;
    background-attachment: fixed !important;
}
.gradio-container {
    background: transparent !important;
    max-width: 1400px !important;
}

/* 💎 GLASSMORPHISM BLOCKS */
.gradio-accordion, .gradio-html, .gradio-textbox, .gradio-dropdown {
    backdrop-filter: blur(12px) !important;
    -webkit-backdrop-filter: blur(12px) !important;
}

/* 💬 CHAT AREA REFINE */
#aria-chatbot {
    background: rgba(15, 23, 42, 0.2) !important;
    backdrop-filter: blur(20px);
    border: 1px solid rgba(255, 255, 255, 0.05) !important;
    border-radius: 20px !important;
    box-shadow: inset 0 0 40px rgba(0, 0, 0, 0.5);
    padding: 10px !important;
}

/* NEON CHAT BUBBLES */
.message-wrap .message {
    border-radius: 16px !important;
    padding: 14px 20px !important;
    margin-bottom: 12px !important;
    font-size: 0.95rem !important;
    line-height: 1.6 !important;
    box-shadow: 0 4px 15px rgba(0, 0, 0, 0.1) !important;
}

.user {
    background: linear-gradient(135deg, #0ea5e9 0%, #2563eb 100%) !important;
    color: #ffffff !important;
    border-bottom-right-radius: 4px !important;
    border: none !important;
}

.bot {
    background: rgba(30, 41, 59, 0.7) !important;
    color: #f8fafc !important;
    border: 1px solid rgba(255, 255, 255, 0.08) !important;
    border-bottom-left-radius: 4px !important;
}

/* INPUT AREA */
#aria-chatbot + div {
    background: rgba(15, 23, 42, 0.4) !important;
    border: 1px solid rgba(255, 255, 255, 0.05) !important;
    border-radius: 16px !important;
    padding: 4px !important;
    margin-top: 12px !important;
    backdrop-filter: blur(10px) !important;
}

/* STATS CARDS */
.stats-container {
    display: flex;
    gap: 12px;
    margin-bottom: 16px;
}
.stat-card {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    background: rgba(15, 23, 42, 0.6) !important;
    border: 1px solid rgba(255, 255, 255, 0.05) !important;
    border-top: 1px solid rgba(255, 255, 255, 0.1) !important;
    border-radius: 16px !important;
    padding: 16px 8px !important;
    transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
    position: relative;
    overflow: hidden;
}
.stat-card::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0; height: 1px;
    background: linear-gradient(90deg, transparent, rgba(255,255,255,0.2), transparent);
}
.stat-card:hover {
    transform: translateY(-4px);
    border-color: rgba(56, 189, 248, 0.3) !important;
    box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.5), 0 0 15px rgba(56, 189, 248, 0.15);
}
.stat-val {
    font-size: 1.6rem !important;
    font-weight: 700;
    margin-bottom: 4px;
    background: linear-gradient(to bottom, #ffffff, #cbd5e1);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}
.stat-label {
    font-size: 0.7rem;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    font-weight: 600;
}

/* 🧬 MEMORY EXPLORER */
#memory-explorer {
    border: 1px solid rgba(16, 185, 129, 0.15) !important;
    background: linear-gradient(180deg, rgba(15, 23, 42, 0.4) 0%, rgba(2, 6, 23, 0.4) 100%) !important;
}
.memory-item {
    padding: 12px;
    border-radius: 8px;
    margin-bottom: 6px;
    background: rgba(0, 0, 0, 0.2);
    border: 1px solid rgba(255, 255, 255, 0.03);
    transition: all 0.2s;
}
.memory-item:hover {
    background: rgba(56, 189, 248, 0.05);
    border-color: rgba(56, 189, 248, 0.2);
    transform: translateX(4px);
}
.memory-tag {
    font-size: 0.65rem;
    padding: 3px 8px;
    border-radius: 12px;
    background: rgba(56, 189, 248, 0.1);
    border: 1px solid rgba(56, 189, 248, 0.2);
    color: #38bdf8;
    margin-right: 10px;
    text-transform: uppercase;
    font-weight: 600;
    letter-spacing: 0.05em;
}

/* ⚡ STATUS HEADER */
#status-container {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    height: 100%;
}
.pulse-indicator {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    margin-right: 8px;
    box-shadow: 0 0 10px currentColor;
    animation: pulse 2s infinite cubic-bezier(0.4, 0, 0.6, 1);
}

@keyframes pulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: .5; transform: scale(1.5); }
}

/* CUSTOM TITLE */
.title-text h1 {
    font-size: 2.5rem !important;
    background: linear-gradient(to right, #ffffff, #94a3b8);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    font-weight: 800 !important;
    letter-spacing: -0.02em;
    margin-bottom: 0 !important;
}
.title-text p {
    color: #0ea5e9 !important;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    font-size: 0.8rem;
    margin-top: -5px;
    margin-bottom: 10px;
}

/* HIDE FOOTER */
footer { display: none !important; }

/* SMOOTH BUTTONS */
button {
    transition: all 0.2s ease !important;
}
button:hover {
    transform: translateY(-1px);
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2) !important;
}
button:active {
    transform: translateY(1px);
}
"""
