"""Public IDs such as PRJ-0001, backed by integer primary keys."""

import re

from sqlalchemy.orm import Session

from app.doe_engine.errors import DOEError
from app.models import (
    Analysis,
    BatchMix,
    Confirmation,
    ConfirmationValue,
    Design,
    Experiment,
    Factor,
    Optimization,
    Project,
    ResponseValue,
)

_PREFIXES = {
    Project: "PRJ",
    Factor: "FAC",
    Design: "DSN",
    Experiment: "EXP",
    ResponseValue: "RSP",
    Analysis: "ANL",
    Optimization: "OPT",
    BatchMix: "MIX",
    Confirmation: "CNF",
    ConfirmationValue: "CVL",
}


def public_id(model: type, key: int) -> str:
    return f"{_PREFIXES[model]}-{key:04d}"


def get_by_public_id[T](session: Session, model: type[T], value: str) -> T:
    match = re.fullmatch(rf"{_PREFIXES[model]}-([0-9]{{4,9}})", value)
    row = session.get(model, int(match[1])) if match else None
    # Comparing the ID back rejects alternative spellings such as PRJ-00001.
    if row is None or public_id(model, row.id) != value:
        raise DOEError("DOE_NOT_FOUND", "找不到指定的資料。", id=value)
    return row
