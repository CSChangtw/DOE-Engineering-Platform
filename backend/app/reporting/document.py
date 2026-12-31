"""What a report consists of, independent of the file format."""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

# Characters that XML, and therefore Word, does not accept.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def clean(value: object) -> str:
    return _CONTROL.sub("", str(value))


@dataclass
class Heading:
    text: str
    level: int = 1


@dataclass
class Paragraph:
    text: str
    kind: Literal["normal", "note"] = "normal"


@dataclass
class Bullets:
    items: list[str]
    warning: bool = False


@dataclass
class Table:
    """Columns whose title starts with "#" hold numbers and are aligned right."""

    caption: str | None
    columns: list[str]
    rows: list[list[object]]

    def __post_init__(self) -> None:
        self.numeric = [column.startswith("#") for column in self.columns]
        self.columns = [clean(column.removeprefix("#")) for column in self.columns]
        self.rows = [[clean(cell) for cell in row] for row in self.rows]

    def widths(self) -> list[float]:
        """Relative column widths from the text they hold."""
        result = []
        for index, title in enumerate(self.columns):
            cells = [display_width(row[index]) for row in self.rows]
            longest = max(cells, default=0)
            # Numbers must not wrap; titles may wrap once and long texts more often.
            result.append(max(min(longest, 36), display_width(title) / 2, 6) + 3)
        return result


@dataclass
class Surface:
    """Values of a response surface, for formats in which the reader can turn it."""

    labels: tuple[str, str, str]
    x: list[float]
    y: list[float]
    z: list[list[float | None]]


@dataclass
class Figure:
    caption: str
    png: bytes
    surfaces: list[Surface] = field(default_factory=list)


@dataclass
class PageBreak:
    pass


Block = Heading | Paragraph | Bullets | Table | Figure | PageBreak


@dataclass
class Document:
    title: str
    author: str
    blocks: list[Block] = field(default_factory=list)

    def add(self, *blocks: Block) -> None:
        self.blocks += blocks


def display_width(text: str) -> int:
    return max(
        (
            sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in line)
            for line in text.split("\n")
        ),
        default=0,
    )
