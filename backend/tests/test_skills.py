"""The skills must describe the platform as it is: examples run, options and tables are right."""

import importlib
import json
import re

import pytest

from app.agents.instructions import instructions
from app.agents.skills import skills
from app.agents.tools import TOOLS, PreviewInput
from app.doe_engine.base import DesignRequest
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import ENGINES, generate_design, resolve_method

DESIGN = {name: skill for name, skill in skills().items() if skill.category == "doe-design"}


def examples(skill):
    found = re.findall(r"```json\n(.+?)\n```\n共 (\d+) 次試驗", skill.text, re.DOTALL)
    assert len(found) == skill.text.count("```json") > 0
    return [(PreviewInput(**json.loads(body)), int(runs)) for body, runs in found]


def design(body, **extra):
    factors = [factor.model_dump(exclude_none=True) for factor in body.factors]
    request = DesignRequest(factors, {**body.design_options, **extra}, random_seed=1)
    return generate_design(body.method, request)


def test_all_seventeen():
    assert sorted(skill.id for skill in skills().values()) == [f"S{i:02}" for i in range(17)]
    system = instructions()[0]
    for skill in skills().values():
        assert re.fullmatch(r"\d+\.\d+\.\d+", skill.version)
        assert f"`{skill.name}`：{skill.description}" in system
        assert skill.engine == "none" or importlib.import_module(skill.engine)
        assert len(skill.text) < 4000


@pytest.mark.parametrize("name", DESIGN)
def test_examples_and_run_counts(name):
    skill = DESIGN[name]
    for body, runs in examples(skill):
        assert len(design(body).runs) == runs
    method = examples(skill)[0][0].method
    for count, runs in re.findall(r"^\| (\d+) \| (\d+) \|$", skill.text, re.MULTILINE):
        factors = [{"name": f"f{i}", "low": 1, "high": 2} for i in range(int(count))]
        assert len(design(PreviewInput(method=method, factors=factors)).runs) == int(runs)


@pytest.mark.parametrize("name", DESIGN)
def test_options_exist(name):
    """Every option listed is known to the engine; a made-up one is not."""
    bodies = [body for body, _ in examples(DESIGN[name])]
    heads = re.findall(r"^- ((?:`\w+`、?)+)", DESIGN[name].text, re.MULTILINE)
    listed = {option for head in heads for option in re.findall(r"\w+", head)}

    def refused(body, option):
        try:
            design(body, **{option: object()})
        except DOEError as exc:
            return exc.details.get("unknown_options") == [option]
        return False

    def unknown(option):
        return all(refused(body, option) for body in bodies)

    assert unknown("made_up")
    assert [option for option in listed if unknown(option)] == []


def test_every_method_has_a_skill():
    assert {resolve_method(examples(skill)[0][0].method) for skill in DESIGN.values()} == set(ENGINES)
    lines = re.findall(r"^- `(\w+)`（([\w-]+)）：", skills()["doe-method-selection"].text, re.MULTILINE)
    assert {resolve_method(method) for method, _ in lines} == set(ENGINES)
    for method, name in lines:
        assert resolve_method(examples(DESIGN[name])[0][0].method) == resolve_method(method)


def test_only_real_tools_and_skills_are_mentioned():
    for skill in skills().values():
        tools = re.findall(r"\b(?:propose|get|preview|load)_[a-z_]+", skill.text, re.ASCII)
        assert set(tools) <= set(TOOLS), skill.name
        names = re.findall(r"\b[a-z]+(?:-[a-z]+)+\b", re.sub(r"```.*?```", "", skill.text, flags=re.DOTALL))
        assert set(names) <= set(skills()), skill.name


def test_numbers_quoted_in_the_text():
    three = [{"name": f"f{i}", "low": 1, "high": 2} for i in range(5)]
    body = PreviewInput(method="ccd", factors=three, design_options={"fraction": 1})
    assert "`fraction` 1 時是 31 次" in DESIGN["ccd"].text and len(design(body).runs) == 31
    # The platform calls a design a U table only when it is one.
    body = PreviewInput(method="uniform", factors=three[:3], design_options={"construction": "optimized", "runs": 12})
    assert "U" not in str(design(body).metadata["uniformity"].get("table") or "")
