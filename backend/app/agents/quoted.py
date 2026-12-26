"""Measured values may only come from the person: each must stand in their own messages.

The assistant could mistype, convert or invent a number. Comparing with what was typed catches
that before the person is asked to confirm.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

_NUMBER = r"\d+(?:\.\d+)?"


def numbers(text: str) -> Counter[float]:
    """How often each number occurs. Labels such as B1 are not numbers."""
    text = unicodedata.normalize("NFKC", text).replace("−", "-")
    found = Counter(float(n) for n in re.findall(rf"(?<![A-Za-z0-9_.]){_NUMBER}", text))
    # "1,234" may be one number or two; either reading is accepted.
    for group in re.findall(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])", text):
        found[float(group.replace(",", ""))] += 1
    # "40-42" is a range, so a minus sign counts only where no number or label precedes it.
    found.update(-float(n) for n in re.findall(rf"(?<![A-Za-z0-9_.])-({_NUMBER})", text))
    return found


def not_quoted(values: Iterable[float], text: str) -> list[float]:
    """Values that are missing from the text, or used more often than they occur in it."""
    return list((Counter(map(float, values)) - numbers(text)).elements())
