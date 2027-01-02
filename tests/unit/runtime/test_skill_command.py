from __future__ import annotations

from pathlib import Path

from como.entities.skill_def import SkillDef
from como.skills.payload import expand_skill_command

SKILLS = {
    "demo-x": SkillDef(
        name="demo-x", description="d", body="Do the demo.", source="test"
    )
}


def test_slash_command_expands_and_keeps_extra_text() -> None:
    task = expand_skill_command("/demo-x use blue", SKILLS, cwd=Path("."))
    assert task.startswith("Do the demo.")
    assert task.endswith("use blue")


def test_other_text_is_unchanged() -> None:
    for text in ("hello", "/etc/hosts", "/", "/unknown"):
        assert expand_skill_command(text, SKILLS, cwd=Path(".")) == text
