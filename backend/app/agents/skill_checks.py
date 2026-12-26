"""What a skill must pass before it can be published. The text is compared with the platform:
tools must exist, and the examples, options and run counts must be those of the real engine."""

import json
import re
from functools import lru_cache

from app.agents.skills import mentioned_tools
from app.agents.tools import TOOLS, PreviewInput
from app.doe_engine.base import DesignRequest, DesignResult
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import ENGINES, generate_design, resolve_method

MAX_TEXT = 8000
MAX_EXAMPLES = 10
MAX_RUNS = 2000


def examples(text: str) -> list[tuple[str, int]]:
    found = re.findall(r"```json\n(.+?)\n```\n共 (\d+) 次試驗", text, re.DOTALL)
    return [(body, int(runs)) for body, runs in found]


def run_table(text: str) -> list[tuple[int, int]]:
    """Rows of the table of factors and runs, which is about the default options."""
    rows = re.findall(r"^\| (\d+) \| (\d+) \|$", text, re.MULTILINE)
    return [(int(count), int(runs)) for count, runs in rows]


def listed_options(text: str) -> list[str]:
    """Names in backticks at the start of a list item."""
    heads = re.findall(r"^- ((?:`\w+`、?)+)", text, re.MULTILINE)
    return list(dict.fromkeys(option for head in heads for option in re.findall(r"\w+", head)))


def _design(body: PreviewInput, **extra: object) -> DesignResult:
    factors = [factor.model_dump(exclude_none=True) for factor in body.factors or []]
    options = {**body.design_options, "max_runs": MAX_RUNS, **extra}
    return generate_design(body.method, DesignRequest(factors, options, random_seed=1))


def _unknown(body: PreviewInput, option: str) -> bool:
    try:
        _design(body, **{option: object()})
    except DOEError as exc:
        return exc.details.get("unknown_options") == [option]
    except (TypeError, ValueError):
        pass
    return False


def _check_design(engine: str, text: str) -> list[str]:
    found = examples(text)
    if not found or len(found) != text.count("```json"):
        return ["設計方法至少要有一個 JSON 範例，且每個範例的下一行都要寫「共 N 次試驗」。"]
    if len(found) > MAX_EXAMPLES:
        return [f"範例最多 {MAX_EXAMPLES} 個。"]
    problems, bodies = [], []
    for number, (source, runs) in enumerate(found, start=1):
        try:
            body = PreviewInput.model_validate(json.loads(source))
            if type(ENGINES[resolve_method(body.method)]).__module__ != engine:
                problems.append(f"範例 {number} 的方法 {body.method} 不屬於這個 Skill。")
                continue
            actual = len(_design(body).runs)
        except DOEError as exc:
            problems.append(f"範例 {number} 無法產生設計：{exc.message}")
        except (KeyError, TypeError, ValueError):
            problems.append(f"範例 {number} 的格式錯誤。")
        else:
            bodies.append(body)
            if actual != runs:
                problems.append(f"範例 {number} 寫 {runs} 次試驗，實際為 {actual} 次。")
    if not bodies:
        return problems

    for count, runs in run_table(text)[:MAX_EXAMPLES]:
        factors = [{"name": f"f{i}", "low": 1, "high": 2} for i in range(min(count, 60))]
        try:
            body = PreviewInput(method=bodies[0].method, factors=factors[:50])
            actual = len(_design(body).runs) if count <= 50 else None
        except DOEError:
            actual = None
        if actual != runs:
            real = f"實際為 {actual} 次" if actual else "但此方法不支援這個因子數"
            problems.append(f"試驗次數表寫 {count} 個因子 {runs} 次，{real}。")
    problems += [
        f"設計選項 {option} 不存在。"
        for option in listed_options(text)
        if all(_unknown(body, option) for body in bodies)
    ]
    return problems


@lru_cache(maxsize=256)
def check(category: str, engine: str, description: str, text: str) -> tuple[str, ...]:
    """Everything that is wrong, in words for the administrator. Empty if it may be published."""
    problems = []
    if not description.strip() or "\n" in description:
        problems.append("說明必須是一行文字。")
    if not text.strip():
        problems.append("內容不可空白。")
    if len(text) > MAX_TEXT:
        problems.append(f"內容最多 {MAX_TEXT} 個字，目前 {len(text)} 個。")
    problems += [f"工具 {name} 不存在。" for name in sorted(mentioned_tools(text) - set(TOOLS))]
    if category == "doe-design" and not problems:
        problems += _check_design(engine, text)
    return tuple(problems)
