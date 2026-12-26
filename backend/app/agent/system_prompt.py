from __future__ import annotations

from pathlib import Path

from app.scenario.run_snapshot import prompt_path

SYSTEM_PROMPT_PATH = Path(__file__).with_name("prompts") / "system.md"


def build_system_prompt() -> str:
    """Load the project-wide system prompt for Narrative World agents."""
    return prompt_path(SYSTEM_PROMPT_PATH).read_text(encoding="utf-8").strip()
