"""Read-only AI Copilot package for Nissan Kicks 1.6 Advance MT 2022."""

from .copilot import (
    AI_PROFILES,
    COPILOT_SYSTEM_PROMPT,
    ask_copilot,
    list_ollama_models,
    load_ai_config,
    sanitize_ai_config_for_ui,
    save_ai_config,
)

__all__ = [
    "AI_PROFILES",
    "COPILOT_SYSTEM_PROMPT",
    "ask_copilot",
    "list_ollama_models",
    "load_ai_config",
    "sanitize_ai_config_for_ui",
    "save_ai_config",
]
