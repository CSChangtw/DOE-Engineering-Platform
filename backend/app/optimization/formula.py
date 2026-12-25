"""Arithmetic formulas over factors, e.g. ``165 / [水膠比] * 2.8 + 60``.

Factor names go in square brackets. Only numbers, + - * / ** and parentheses are
accepted; the text is parsed to a syntax tree and never executed as Python.
"""

import ast
import operator
import re
from collections.abc import Callable, Mapping

import numpy as np

from app.doe_engine.errors import DOEError

MAX_LENGTH = 1000
_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}

Evaluator = Callable[[Mapping[str, np.ndarray]], np.ndarray]


def parse_formula(text: str, factors: list[str]) -> Evaluator:
    """Return a function computing the formula from actual (not coded) factor settings."""

    def invalid(reason: str) -> DOEError:
        return DOEError("DOE_INVALID_INPUT", "公式不正確。", formula=text[:200], reason=reason)

    if len(text) > MAX_LENGTH:
        raise invalid(f"公式不可超過 {MAX_LENGTH} 字。")
    used: list[str] = []

    def placeholder(match: re.Match) -> str:
        name = match[1].strip()
        if name not in factors:
            raise invalid(f"沒有連續因子「{name}」。")
        used.append(name)
        return f" factor_{len(used) - 1} "

    source = re.sub(r"\[([^\[\]]*)\]", placeholder, text).strip()
    try:
        tree = ast.parse(source, mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise invalid("無法解讀，因子名稱請用中括號，例如 [水膠比]。") from exc

    def check(node: ast.AST) -> None:
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            check(node.left)
            check(node.right)
        elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            check(node.operand)
        elif isinstance(node, ast.Constant):
            if type(node.value) not in (int, float):
                raise invalid("只能使用數值。")
        elif not (isinstance(node, ast.Name) and re.fullmatch(r"factor_\d+", node.id)):
            raise invalid("只能使用數值、中括號內的因子、+ - * / ** 與括號。")
        elif int(node.id[7:]) >= len(used):
            raise invalid("因子名稱請用中括號，例如 [水膠比]。")

    try:
        check(tree)
    except RecursionError as exc:
        raise invalid("公式過於複雜。") from exc

    def compute(node: ast.AST, settings: Mapping[str, np.ndarray]):
        if isinstance(node, ast.BinOp):
            return _BINARY[type(node.op)](
                compute(node.left, settings), compute(node.right, settings)
            )
        if isinstance(node, ast.UnaryOp):
            return _UNARY[type(node.op)](compute(node.operand, settings))
        if isinstance(node, ast.Constant):
            # NumPy floats overflow to inf; Python ints would grow without limit.
            return np.float64(node.value)
        return settings[used[int(node.id[7:])]]

    def evaluate(settings: Mapping[str, np.ndarray]) -> np.ndarray:
        size = len(next(iter(settings.values())))
        with np.errstate(all="ignore"):
            return np.broadcast_to(compute(tree, settings), (size,)).astype(float)

    return evaluate
