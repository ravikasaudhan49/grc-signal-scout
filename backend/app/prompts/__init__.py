"""Prompts live as markdown files in this folder; code only fills in the $placeholders."""

from pathlib import Path
from string import Template

FOLDER = Path(__file__).parent


def load_prompt(prompt: str, **values: object) -> str:
    text = (FOLDER / f"{prompt}.md").read_text(encoding="utf-8")
    return Template(text).substitute(values)
