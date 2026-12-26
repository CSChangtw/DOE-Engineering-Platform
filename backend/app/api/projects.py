from fastapi import APIRouter
from sqlalchemy import literal, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import parse_continuous
from app.doe_engine.full_factorial import factor_levels
from app.doe_engine.mixture import parse_component
from app.models import Factor, FactorLevel, Project, ProjectMember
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
    _check_factor(body)
    factor = Factor(
        project_id=project.id,
        level_rows=[
            FactorLevel(position=position, value=value)
            for position, value in enumerate(body.levels or [])
        ],
        **body.model_dump(exclude={"levels"}),
    )
    session.add(factor)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError("DOE_CONFLICT", "專案中已有同名因子。", factor=body.name) from exc
    return _factor_read(factor)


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
