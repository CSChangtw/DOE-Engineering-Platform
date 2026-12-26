"""Public IDs such as PRJ-0001, backed by integer primary keys."""

import re

from sqlalchemy.orm import Session

from app.api.access import allowed
from app.doe_engine.errors import DOEError
from app.models import (
    AgentAction,
    AgentTask,
    Analysis,
    BatchMix,
    Confirmation,
    ConfirmationValue,
    Design,
    Experiment,
    Factor,
    FactorConstraint,
    Optimization,
    Project,
    Report,
    ResponseValue,
    SignalAnalysis,
    SkillVersion,
    User,
)

_PREFIXES = {
    Project: "PRJ",
    Factor: "FAC",
    FactorConstraint: "LIM",
    Design: "DSN",
    Experiment: "EXP",
    ResponseValue: "RSP",
    Analysis: "ANL",
    SignalAnalysis: "SNR",
    Optimization: "OPT",
    BatchMix: "MIX",
    Confirmation: "CNF",
    ConfirmationValue: "CVL",
    User: "USR",
    Report: "RPT",
    AgentTask: "AGT",
    AgentAction: "ACT",
    SkillVersion: "SKV",
}


def public_id(model: type, key: int) -> str:
    return f"{_PREFIXES[model]}-{key:04d}"


def public_id_of_table(table: str | None, key: int | None) -> str | None:
    """Public ID for an audit line, or None for tables without one."""
    for model in _PREFIXES:
        if model.__tablename__ == table and key is not None:
            return public_id(model, key)
    return None


def parse_public_id(model: type, value: str) -> int | None:
    match = re.fullmatch(rf"{_PREFIXES[model]}-([0-9]{{4,9}})", value)
    # Comparing the ID back rejects alternative spellings such as PRJ-00001.
    return int(match[1]) if match and public_id(model, int(match[1])) == value else None


def get_by_public_id[T](
    session: Session, model: type[T], value: str, *, need: str | None = None
) -> T:
    """Load a record the signed-in user may access.

    Someone else's record looks the same as a missing one. `need` overrides the project role
    required, which is otherwise viewer for reading and editor for writing.
    """
    key = parse_public_id(model, value)
    row = None if key is None else session.get(model, key)
    if row is None or not allowed(session, row, need):
        raise DOEError("DOE_NOT_FOUND", "找不到指定的資料。", id=value)
    return row
