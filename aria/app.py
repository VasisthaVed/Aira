import gradio as gr
from aria.ui_styles import ARIA_THEME, ARIA_CSS
from aria.ui_logic import UILogic

ui_engine = UILogic()

def launch_ui():
    with gr.Blocks(title="ARIA | Intelligence Layer") as demo:
        
        with gr.Row(elem_id="main-container"):
            # ── LEFT: CHAT AREA ─────────────────────────────────────────────
            with gr.Column(scale=8):
                with gr.Row():
                    gr.Markdown("# Varuna\nARIA Intelligence Layer", elem_classes=["title-text"])
                    status_label = gr.HTML(ui_engine.get_status_text(), elem_id="status-container")
                
                # The Chat interface
                chatbot = gr.Chatbot(
                    elem_id="aria-chatbot",
                    show_label=False,
                    height=680,
                )
                
                with gr.Row():
                    msg = gr.Textbox(
                        placeholder="Speak naturally...",
                        show_label=False,
                        scale=9,
                        container=False
                    )
                    submit_btn = gr.Button("→", variant="primary", scale=1)
                
                gr.Examples(
                    ["What have you learned about me?", "How can I improve my communication style?", "Extract the key facts from our session."],
                    inputs=msg
                )

            # ── RIGHT: TOGGLEABLE DASHBOARD ─────────────────────────────────
            with gr.Column(scale=4):
                stats_box = gr.HTML(ui_engine.get_stats_html())
                
                with gr.Accordion("⚙ Core Engine Settings", open=True, elem_classes=["gradio-accordion"]):
                    with gr.Row():
                        backend_dropdown = gr.Dropdown(
                            choices=["auto", "gemini_free", "ollama", "openai", "xai", "claude", "openrouter"],
                            label="Backend",
                            value=ui_engine.engine.connector.backend,
                            interactive=True,
                            filterable=False,
                            scale=1
                        )
                    api_key_input = gr.Textbox(label="API Key / Token", type="password", placeholder="Paste key here...", scale=2)
                    save_settings_btn = gr.Button("Update Engine", variant="primary", size="sm")
                    settings_status = gr.Markdown("[dim]ARIA will auto-detect your key type.[/dim]")
                
                with gr.Accordion("👤 Profile Identity", open=False, elem_classes=["gradio-accordion"]):
                    name_input = gr.Textbox(label="Preferred Name", placeholder="Who are you?")
                    length_input = gr.Dropdown(choices=["short", "medium", "long"], label="Response Calibration")
                    style_input = gr.Textbox(label="Persona Style", placeholder="e.g. blunt, academic...")
                    top_topics = gr.Textbox(label="Topic Clusters", interactive=False)
                    
                    save_prof_btn = gr.Button("Sync Profile", size="sm")
                    prof_status = gr.Markdown("[dim]Manually calibrate the learning engine.[/dim]")
                    
                with gr.Accordion("🧠 Personality Vector", open=False, elem_classes=["gradio-accordion"]):
                    personality_info = gr.JSON(label="OCEAN Trait Distribution")
                    
                with gr.Accordion("🎯 Intent Calibration", open=False, elem_classes=["gradio-accordion"]):
                    gr.Markdown("[dim]Manually correct the last intent to improve the classification tool.[/dim]")
                    correct_intent_input = gr.Dropdown(
                        choices=["quick_answer", "ideas", "task", "conversation", "deep_help"],
                        label="Correct Last Intent",
                        filterable=False
                    )
                    calibrate_btn = gr.Button("Calibrate Intent", size="sm")
                    cal_status = gr.Markdown("")

                with gr.Accordion("🧬 Memory Explorer", open=True, elem_id="memory-explorer", elem_classes=["gradio-accordion"]):
                    gr.Markdown("ARIA's current semantic understanding of you.")
                    memory_display = gr.HTML(ui_engine.get_memory_html())
                    refresh_mem_btn = gr.Button("Sync Memory", size="sm")
        
        # ── EVENT HANDLING ────────────────────────────────────────────────────
        
        def chat_stream(user_text, history):
            for state_update, _ in ui_engine.process_message_stream(user_text, history):
                yield state_update, ""
                
        def refresh_stats():
            return ui_engine.get_stats_html()

        def load_initial_profile():
            name, length, style, topics = ui_engine.get_profile_data()
            raw = ui_engine.store.get_preference("personality_scores")
            personality = raw if raw else "{}"
            return name, length, style, topics, personality

        # Initial Load
        demo.load(load_initial_profile, outputs=[name_input, length_input, style_input, top_topics, personality_info])

        # Interaction Loop
        msg.submit(chat_stream, [msg, chatbot], [chatbot, msg]).then(
            refresh_stats, None, stats_box
        ).then(
            lambda: ui_engine.get_memory_html(), None, memory_display
        )
        
        submit_btn.click(chat_stream, [msg, chatbot], [chatbot, msg]).then(
            refresh_stats, None, stats_box
        ).then(
            lambda: ui_engine.get_memory_html(), None, memory_display
        )

        # Dashboard Buttons
        save_prof_btn.click(ui_engine.save_profile_edits, [name_input, length_input, style_input], prof_status)
        
        # Reactive Backend Switching
        backend_dropdown.change(ui_engine.update_engine_settings, [api_key_input, backend_dropdown], [settings_status, backend_dropdown]).then(
            ui_engine.get_status_text, None, status_label
        )
        api_key_input.submit(ui_engine.update_engine_settings, [api_key_input, backend_dropdown], [settings_status, backend_dropdown]).then(
            ui_engine.get_status_text, None, status_label
        )
        save_settings_btn.click(ui_engine.update_engine_settings, [api_key_input, backend_dropdown], [settings_status, backend_dropdown]).then(
            ui_engine.get_status_text, None, status_label
        )
        
        calibrate_btn.click(ui_engine.calibrate_intent, [correct_intent_input], cal_status)
        refresh_mem_btn.click(ui_engine.get_memory_html, None, memory_display)

    return demo, ARIA_THEME, ARIA_CSS
