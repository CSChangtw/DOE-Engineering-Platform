from fastapi import APIRouter
from sqlalchemy import literal, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.doe_engine.constraints import (
    MAX_CONSTRAINTS,
    check_against_factors,
    parse_constraint,
)
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import parse_continuous
from app.doe_engine.full_factorial import factor_levels
from app.doe_engine.mixture import parse_component
from app.models import Factor, FactorConstraint, FactorLevel, Project, ProjectMember
from app.schemas.constraint import ConstraintCreate, ConstraintRead
from app.schemas.factor import FactorCreate, FactorRead
from app.schemas.project import ProjectCreate, ProjectRead

router = APIRouter(prefix="/projects")


def _project_read(project: Project, role: str) -> ProjectRead:
    return ProjectRead(
        project_id=public_id(Project, project.id),
        name=project.name,
        description=project.description,
        domain=project.domain,
        role=role,
        created_by=project.author,
    )


def _factor_read(factor: Factor) -> FactorRead:
    return FactorRead(
        factor_id=public_id(Factor, factor.id),
        name=factor.name,
        type=factor.type,
        unit=factor.unit,
        low=factor.low,
        high=factor.high,
        levels=factor.levels,
        limit_min=factor.limit_min,
        limit_max=factor.limit_max,
    )


def _check_factor(body: FactorCreate) -> None:
    """Apply the engines' own rules, so a stored factor is always usable by a design."""
    spec = body.model_dump(exclude_none=True)
    if body.type == "mixture":
        parse_component(spec)
        return
    if body.type == "categorical":
        numeric = {"low", "high", "limit_min", "limit_max"} & set(spec)
        if numeric:
            raise DOEError(
                "DOE_INVALID_INPUT",
                "類別因子不可設定數值範圍。",
                factor=body.name,
                fields=sorted(numeric),
            )
    elif body.levels is None or body.low is not None or body.high is not None:
        parse_continuous(spec)
    factor_levels(spec)


@router.post("", status_code=201, tags=["projects"])
def create_project(body: ProjectCreate, session: SessionDep) -> ProjectRead:
    project = Project(**body.model_dump())
    session.add(project)
    session.flush()
    actor = session.info["actor"]
    session.add(ProjectMember(project_id=project.id, user_id=actor.user_id, role="owner"))
    session.commit()
    return _project_read(project, "owner")


@router.get("", tags=["projects"])
def list_projects(session: SessionDep, limit: Limit = 50, offset: Offset = 0) -> list[ProjectRead]:
    """The user's projects; administrators see all."""
    actor = session.info["actor"]
    if actor.is_admin:
        query = select(Project, literal("owner"))
    else:
        query = (
            select(Project, ProjectMember.role)
            .join(ProjectMember, ProjectMember.project_id == Project.id)
            .where(ProjectMember.user_id == actor.user_id)
        )
    rows = session.execute(query.order_by(Project.id).limit(limit).offset(offset))
    return [_project_read(project, role) for project, role in rows]


@router.get("/{project_id}", tags=["projects"])
def get_project(project_id: str, session: SessionDep) -> ProjectRead:
    project = get_by_public_id(session, Project, project_id)
    return _project_read(project, session.info["project_role"])


@router.post("/{project_id}/factors", status_code=201, tags=["factors"])
def create_factor(project_id: str, body: FactorCreate, session: SessionDep) -> FactorRead:
    project = get_by_public_id(session, Project, project_id)
    factor = build_factor(project, body)
    session.add(factor)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError("DOE_CONFLICT", "專案中已有同名因子。", factor=body.name) from exc
    return _factor_read(factor)


def build_factor(project: Project, body: FactorCreate) -> Factor:
    """Check a factor without storing it."""
    _check_factor(body)
    return Factor(
        project_id=project.id,
        level_rows=[
            FactorLevel(position=position, value=value)
            for position, value in enumerate(body.levels or [])
        ],
        **body.model_dump(exclude={"levels"}),
    )


@router.get("/{project_id}/factors", tags=["factors"])
def list_factors(project_id: str, session: SessionDep) -> list[FactorRead]:
    project = get_by_public_id(session, Project, project_id)
    query = select(Factor).where(Factor.project_id == project.id).order_by(Factor.id)
    return [_factor_read(factor) for factor in session.scalars(query)]


@router.delete("/{project_id}/factors/{factor_id}", status_code=204, tags=["factors"])
def delete_factor(project_id: str, factor_id: str, session: SessionDep) -> None:
    """Existing designs are unaffected: each keeps its own copy of the factors."""
    project = get_by_public_id(session, Project, project_id)
    factor = get_by_public_id(session, Factor, factor_id)
    if factor.project_id != project.id:
        raise DOEError("DOE_NOT_FOUND", "專案中沒有此因子。", id=factor_id)
    session.delete(factor)
    session.commit()


def _constraint_rows(session: SessionDep, project: Project) -> list[FactorConstraint]:
    query = select(FactorConstraint).where(FactorConstraint.project_id == project.id)
    return list(session.scalars(query.order_by(FactorConstraint.id)))


def _factor_names(session: SessionDep, project: Project) -> set[str]:
    return set(session.scalars(select(Factor.name).where(Factor.project_id == project.id)))


def _constraint_read(row: FactorConstraint, names: set[str]) -> ConstraintRead:
    return ConstraintRead(
        constraint_id=public_id(FactorConstraint, row.id),
        label=parse_constraint(row.as_dict()).label,
        missing_factors=[name for name in row.terms if name not in names],
        **row.as_dict(),
    )


@router.post("/{project_id}/constraints", status_code=201, tags=["factors"])
def create_constraint(
    project_id: str, body: ConstraintCreate, session: SessionDep
) -> ConstraintRead:
    """Limit a combination of factors, for every design made in the project from now on."""
    project = get_by_public_id(session, Project, project_id)
    row = build_constraint(session, project, body)
    session.add(row)
    session.commit()
    return _constraint_read(row, _factor_names(session, project))


def build_constraint(
    session: SessionDep, project: Project, body: ConstraintCreate
) -> FactorConstraint:
    """Check a limit against the project without storing it."""
    constraint = parse_constraint(body.model_dump())
    factors = session.scalars(select(Factor).where(Factor.project_id == project.id)).all()
    check_against_factors(
        constraint,
        [
            {"name": f.name, "type": f.type, "low": f.low, "high": f.high, "levels": f.levels}
            for f in factors
        ],
    )
    existing = _constraint_rows(session, project)
    if any(parse_constraint(row.as_dict()) == constraint for row in existing):
        raise DOEError("DOE_CONFLICT", f"專案中已有限制「{constraint.label}」。")
    if len(existing) >= MAX_CONSTRAINTS:
        raise DOEError("DOE_INVALID_INPUT", f"每個專案最多 {MAX_CONSTRAINTS} 個限制。")
    return FactorConstraint(
        project_id=project.id, terms=constraint.terms, low=constraint.low, high=constraint.high
    )


@router.get("/{project_id}/constraints", tags=["factors"])
def list_constraints(project_id: str, session: SessionDep) -> list[ConstraintRead]:
    project = get_by_public_id(session, Project, project_id)
    names = _factor_names(session, project)
    return [_constraint_read(row, names) for row in _constraint_rows(session, project)]


@router.delete("/{project_id}/constraints/{constraint_id}", status_code=204, tags=["factors"])
def delete_constraint(project_id: str, constraint_id: str, session: SessionDep) -> None:
    """Existing designs are unaffected: each keeps its own copy of the constraints."""
    project = get_by_public_id(session, Project, project_id)
    row = get_by_public_id(session, FactorConstraint, constraint_id)
    if row.project_id != project.id:
        raise DOEError("DOE_NOT_FOUND", "專案中沒有此限制。", id=constraint_id)
    session.delete(row)
    session.commit()
