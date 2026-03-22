"""
directive_loader.py — Loads AGENTS.md and per-skill directive .md files from
the directives/ folder and assembles them into a Claude system prompt.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

DIRECTIVES_DIR = Path(__file__).parent / "directives"


def load_agents_md() -> str:
    """Load the master AGENTS.md brain rules file."""
    agents_file = DIRECTIVES_DIR / "AGENTS.md"
    if not agents_file.exists():
        logger.warning("AGENTS.md not found — using empty master prompt")
        return ""
    return agents_file.read_text(encoding="utf-8")


def load_all_directives() -> dict[str, str]:
    """
    Load every *.md file in directives/ except AGENTS.md.
    Returns { skill_name: markdown_content } mapping.
    """
    if not DIRECTIVES_DIR.exists():
        logger.warning(f"Directives folder not found: {DIRECTIVES_DIR}")
        return {}

    directives: dict[str, str] = {}
    for md_file in sorted(DIRECTIVES_DIR.glob("*.md")):
        if md_file.name == "AGENTS.md":
            continue
        skill_name = md_file.stem  # e.g. "get_weather"
        directives[skill_name] = md_file.read_text(encoding="utf-8")
        logger.debug(f"Loaded directive: {skill_name}")

    logger.info(f"Loaded {len(directives)} skill directive(s): {list(directives.keys())}")
    return directives


def build_system_prompt(memory_context: str = "") -> str:
    """
    Assemble the full system prompt for Claude:
      1. AGENTS.md master rules
      2. All per-skill directives
      3. User memory context (from memory_db)
    """
    agents_md = load_agents_md()
    directives = load_all_directives()

    parts: list[str] = [agents_md]

    if directives:
        parts.append("\n\n---\n## Available Skill Directives\n")
        for skill_name, content in directives.items():
            parts.append(f"\n### Skill: {skill_name}\n{content}")

    if memory_context.strip():
        parts.append(f"\n\n---\n## User Memory\n{memory_context}")

    return "\n".join(parts)
