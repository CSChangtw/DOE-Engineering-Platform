"""SKILL.md files: what the assistant should know about a method, with a version to trace."""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

FOLDER = Path(__file__).parent / "skills"


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    version: str
    category: str
    engine: str  # the Python module that does the calculations, or "none"
    description: str
    text: str


def _read(path: Path) -> Skill:
    match = re.fullmatch(r"---\n(.+?)\n---\n(.+)", path.read_text(encoding="utf-8"), re.DOTALL)
    if not match:
        raise ValueError(f"{path} has no front matter.")
    fields = dict(line.split(": ", 1) for line in match[1].splitlines())
    skill = Skill(**fields, text=match[2].strip())
    if skill.name != path.parent.name:
        raise ValueError(f"{path} is named {skill.name}.")
    return skill


@cache
def skills() -> dict[str, Skill]:
    return {skill.name: skill for skill in map(_read, sorted(FOLDER.glob("*/SKILL.md")))}
