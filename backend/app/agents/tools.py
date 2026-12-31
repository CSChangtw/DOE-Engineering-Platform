"""What the assistant can do: read the project, and propose changes for a person to confirm.

Reading tools run at once with the user's own access, limited to viewing. A proposal is checked
and stored as a request body; `carry_out` runs it only after the user confirms.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents import skills
from app.agents.quoted import not_quoted
from app.api import analysis, confirmations, designs, optimization, projects, reports, signal
from app.api.ids import get_by_public_id, public_id
from app.api.outdated import outdated_notes
from app.doe_engine.constraints import parse_constraint
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import RECORDED, resolve_method
from app.models import (
    Analysis,
    Confirmation,
    Design,
    Factor,
    Optimization,
    Project,
    SignalAnalysis,
)
from app.reporting.content import METHODS
from app.schemas.analysis import AnalysisCreate, ModelSpec
from app.schemas.base import RequestModel
from app.schemas.confirmation import (
    ConfirmationCreate,
    ConfirmationMixImport,
    ConfirmationMixRow,
    ConfirmationValueImport,
    ConfirmationValueRow,
)
from app.schemas.constraint import ConstraintCreate
from app.schemas.design import DesignCreate
from app.schemas.factor import FactorCreate
from app.schemas.optimization import Criterion, EvaluateRequest, FactorLimit, OptimizationCreate
from app.schemas.recommendation import Purpose, RecommendationRequest
from app.schemas.report import ReportCreate
from app.schemas.signal import SignalCreate, SignalGoal
from app.services.responses import fetch, responses_query

METHOD_HELP = "方法名稱，例如 ccd、bbd、full_factorial；見 doe-method-selection"


@dataclass
class Reading:
    summary: str
    data: Any


@dataclass
class Proposal:
    summary: str
    body: dict[str, Any]  # the exact request that runs when the user confirms
    notes: list[str] = field(default_factory=list)
    data: Any = None  # only for the assistant
    topic: str = ""  # a later proposal on the same topic replaces this one


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    model: type[RequestModel]
    run: Callable[[Session, Project, Any], Reading | Proposal]
    carry_out: Callable[[Session, Project, dict[str, Any]], tuple[str | None, Any]] | None = None

    def definition(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.model.model_json_schema(),
        }


def compact(value: Any) -> Any:
    """Six significant digits are more than any of these numbers mean, and cost less."""
    if isinstance(value, float):
        return float(f"{value:.6g}")
    if isinstance(value, dict):
        return {key: compact(item) for key, item in value.items() if item is not None}
    if isinstance(value, list | tuple):
        return [compact(item) for item in value]
    return value


def _in_project[T](session: Session, project: Project, model: type[T], key: str) -> T:
    """The user may have other projects; this conversation is about one."""
    row = get_by_public_id(session, model, key)
    design = row if isinstance(row, Design) else session.get(Design, row.design_id)
    if design.project_id != project.id:
        raise DOEError("DOE_NOT_FOUND", "此專案中找不到指定的資料。", id=key)
    return row


# --- What the assistant is shown. No names of people, and no single specimen values. ---


def _design_line(session: Session, design: Design) -> dict[str, Any]:
    summary = designs._summary_fields(design)
    return {key: summary[key] for key in ("design_id", "method", "design_size")}


def project_view(session: Session, project: Project) -> dict[str, Any]:
    key = public_id(Project, project.id)
    constraints = projects.list_constraints(key, session)
    rows = session.scalars(
        select(Design).where(Design.project_id == project.id).order_by(Design.id.desc()).limit(50)
    )
    return {
        "project_id": key,
        "name": project.name,
        "description": project.description,
        "factors": [
            factor.model_dump(exclude={"factor_id"}) for factor in projects.list_factors(key, session)
        ],
        "constraints": [row.label for row in constraints if not row.missing_factors],
        "newest_designs_first": [_design_line(session, design) for design in rows],
    }


def design_view(session: Session, design: Design, include_runs: bool) -> dict[str, Any]:
    measured: dict[tuple[str, float], dict[str, Any]] = {}
    runs: dict[tuple[str, float], set[int]] = {}
    batches: dict[tuple[str, float], set[int]] = {}
    for row in fetch(session, responses_query(design)):
        key = (row.response.name, row.response.age_days)
        entry = measured.setdefault(
            key, {"response": key[0], "age_days": key[1], "unit": row.response.unit, "specimens": 0}
        )
        entry["specimens"] += 1
        runs.setdefault(key, set()).add(row.run.run_order)
        batches.setdefault(key, set()).add(row.batch.id)
    every_run = {run.run_order for run in design.runs}
    for key, entry in measured.items():
        entry["batches"] = len(batches[key])
        entry["runs_without_data"] = sorted(every_run - runs[key])

    query = select(Analysis).where(Analysis.design_id == design.id).order_by(Analysis.id)
    analyses = {public_id(Analysis, row.id): row for row in session.scalars(query)}
    outdated = outdated_notes(session, design, analyses)
    key = public_id(Design, design.id)
    view = {
        **_design_line(session, design),
        "factors": design.factors,
        "options": design.options,
        "constraints": design.constraints or [],
        "warnings": design.details["warnings"],
        "measurements": list(measured.values()),
        "analyses": [
            {
                "analysis_id": name,
                "response": row.response,
                "age_days": row.age_days,
                "model": row.request["model"],
                "outdated": outdated[name],
            }
            for name, row in analyses.items()
        ],
        "signal_to_noise": [
            row.model_dump(include={"signal_id", "response", "age_days"})
            for row in signal.list_signal_analyses(key, session)
        ],
        "optimizations": [
            row.model_dump(include={"optimization_id", "criteria", "desirability"})
            for row in optimization.list_optimizations(key, session)
        ],
        "confirmations": [
            row.model_dump(exclude={"created_by", "created_at"})
            for row in confirmations.list_confirmations(key, session)
        ],
    }
    if include_runs:
        view["runs"] = [
            {"run_order": run.run_order, "point_type": run.point_type, "settings": run.actual}
            for run in design.runs
        ]
    return view


def analysis_view(session: Session, row: Analysis) -> dict[str, Any]:
    key = public_id(Analysis, row.id)
    result = {name: value for name, value in row.result.items() if name != "diagnostics"}
    tests = row.result.get("diagnostics", {})
    result["diagnostics"] = {k: v for k, v in tests.items() if not isinstance(v, list)}
    design = session.get(Design, row.design_id)
    return {
        "analysis_id": key,
        "design_id": public_id(Design, row.design_id),
        "response": row.response,
        "age_days": row.age_days,
        "outdated": outdated_notes(session, design, {key: row})[key],
        "interpretation": analysis.get_interpretation(key, session).model_dump(),
        "result": result,
    }


def signal_view(row: SignalAnalysis) -> dict[str, Any]:
    return {
        "signal_id": public_id(SignalAnalysis, row.id),
        "design_id": public_id(Design, row.design_id),
        "response": row.response,
        "age_days": row.age_days,
        "result": row.result,
    }


def confirmation_view(session: Session, row: Confirmation) -> dict[str, Any]:
    """Batch averages and conclusions; single specimens only by label."""
    read = confirmations.confirmation_read(session, row)
    return {
        **read.model_dump(
            include={
                "confirmation_id", "optimization_id", "settings", "planned_batches", "status",
                "checks", "warnings",
            }
        ),
        "recorded_specimens": [
            f"{value.analysis_id}/{value.batch}/{value.specimen}"
            for value in read.values if not value.superseded
        ],
        "batches_with_actual_mix": [mix.batch for mix in read.mixes if not mix.superseded],
    }


def optimization_view(session: Session, row: Optimization) -> dict[str, Any]:
    read = optimization.optimization_read(row)
    return {
        **read.model_dump(include={"optimization_id", "design_id", "solution", "warnings"}),
        "request": read.request,
        "note": "所有數值都是模型預測值，不是實測值。",
    }


# --- Reading ---


class Nothing(RequestModel):
    pass


class SkillInput(RequestModel):
    name: str = Field(description="Skill 名稱")


class DesignInput(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    include_runs: bool = Field(default=False, description="是否列出每次試驗的因子設定")


class AnalysisInput(RequestModel):
    analysis_id: str = Field(examples=["ANL-0001"])


class SignalInput(RequestModel):
    signal_id: str = Field(examples=["SNR-0001"])


class OptimizationInput(RequestModel):
    optimization_id: str = Field(examples=["OPT-0001"])


class ConfirmationInput(RequestModel):
    confirmation_id: str = Field(examples=["CNF-0001"])


class PredictInput(OptimizationInput, EvaluateRequest):
    pass


class RecommendInput(RequestModel):
    purpose: Purpose
    factors: list[FactorCreate] | None = Field(
        default=None, max_length=50, description="省略時使用專案的全部因子"
    )
    max_runs: int | None = Field(default=None, ge=1, le=200, description="最多獨立拌次數")
    region_known: bool = Field(default=True, description="已大致知道最佳條件的範圍")
    avoid_extremes: bool = Field(default=False, description="所有因子同時極端的組合做不出來")
    mixture_total: float = Field(default=1, gt=0)


class PreviewInput(RequestModel):
    method: str = Field(description=METHOD_HELP)
    factors: list[FactorCreate] | None = Field(
        default=None, max_length=50, description="省略時使用專案的全部因子"
    )
    design_options: dict[str, Any] = Field(default_factory=dict)


def _load_skill(session: Session, project: Project, body: SkillInput) -> Reading:
    row = skills.load(session, body.name, TOOLS)
    return Reading(f"載入 Skill {body.name} {row.label}", row.text)


def _get_project(session: Session, project: Project, _: Nothing) -> Reading:
    return Reading("讀取專案的因子、限制與設計清單", project_view(session, project))


def _get_design(session: Session, project: Project, body: DesignInput) -> Reading:
    design = _in_project(session, project, Design, body.design_id)
    return Reading(f"讀取設計 {body.design_id}", design_view(session, design, body.include_runs))


def _get_analysis(session: Session, project: Project, body: AnalysisInput) -> Reading:
    row = _in_project(session, project, Analysis, body.analysis_id)
    return Reading(f"讀取分析 {body.analysis_id}（{row.response}）", analysis_view(session, row))


def _get_signal(session: Session, project: Project, body: SignalInput) -> Reading:
    row = _in_project(session, project, SignalAnalysis, body.signal_id)
    return Reading(f"讀取 S/N 比分析 {body.signal_id}（{row.response}）", signal_view(row))


def _get_optimization(session: Session, project: Project, body: OptimizationInput) -> Reading:
    row = _in_project(session, project, Optimization, body.optimization_id)
    return Reading(f"讀取最佳化 {body.optimization_id}", optimization_view(session, row))


def _get_confirmation(session: Session, project: Project, body: ConfirmationInput) -> Reading:
    row = _in_project(session, project, Confirmation, body.confirmation_id)
    return Reading(f"讀取確認試驗 {body.confirmation_id}", confirmation_view(session, row))


def _predict(session: Session, project: Project, body: PredictInput) -> Reading:
    _in_project(session, project, Optimization, body.optimization_id)
    request = EvaluateRequest(settings=body.settings)
    solution = optimization.evaluate_settings(body.optimization_id, request, session)
    settings = "、".join(f"{name} {value}" for name, value in body.settings.items())
    return Reading(f"以模型試算：{settings}", solution.model_dump())


def _recommend(session: Session, project: Project, body: RecommendInput) -> Reading:
    request = RecommendationRequest(
        project_id=public_id(Project, project.id), **body.model_dump(exclude_unset=True)
    )
    result = designs.recommend_methods(request, session).model_dump()
    for item in result["recommendations"]:
        del item["criteria"]
    return Reading("依研究目的比較設計方法", result)


def _check_method(method: str) -> None:
    if resolve_method(method) == RECORDED:
        raise DOEError(
            "DOE_METHOD_NOT_SUPPORTED",
            "既有試驗的配比必須由使用者在網頁的「產生新設計」登錄，AI 不可代填。",
        )


def _preview(session: Session, project: Project, body: PreviewInput) -> Reading:
    _check_method(body.method)
    request = DesignCreate(
        project_id=public_id(Project, project.id), **body.model_dump(exclude_unset=True)
    )
    found = designs.preview_design(request, session)
    data = found.model_dump(exclude={"design_matrix"})
    return Reading(f"試算設計 {body.method}：{found.design_size} 次試驗", data)


# --- Proposals ---


class FactorsInput(RequestModel):
    factors: list[FactorCreate] = Field(min_length=1, max_length=20)


class ProposeDesign(RequestModel):
    method: str = Field(description=METHOD_HELP)
    factor_names: list[str] | None = Field(
        default=None, description="要納入的專案因子；省略時為全部。因子須先存在於專案"
    )
    design_options: dict[str, Any] = Field(default_factory=dict)


class ProposeAnalysis(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    response: str
    age_days: float | None = Field(default=None, ge=0, description="只有一個齡期時可省略")
    model: ModelSpec = Field(default_factory=ModelSpec)


class ProposeSignal(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    response: str
    age_days: float | None = Field(default=None, ge=0, description="只有一個齡期時可省略")
    goal: SignalGoal = Field(description="larger 望大、smaller 望小、nominal 望目")


class ProposeOptimization(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    criteria: list[Criterion] = Field(min_length=1, max_length=10)
    factor_limits: dict[str, FactorLimit] = Field(default_factory=dict)
    confirmation_batches: int = Field(default=3, ge=1, le=20)


class ProposeValues(ConfirmationInput):
    analysis_id: str = Field(description="此數據要驗證的分析", examples=["ANL-0001"])
    rows: list[ConfirmationValueRow] = Field(
        min_length=1, max_length=200, description="使用者訊息中的實測值，原樣填入"
    )


class ProposeMixes(ConfirmationInput):
    rows: list[ConfirmationMixRow] = Field(
        min_length=1, max_length=20,
        description="每個拌次給全部連續因子；使用者沒有提到的因子填預定值",
    )


class ProposeReport(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    title: str | None = Field(default=None, min_length=1, max_length=200)


def _describe(factor: FactorCreate) -> str:
    if factor.low is not None:
        text = f"{factor.low:g} 至 {factor.high:g}" if factor.high is not None else ""
    else:
        text = "、".join(str(level) for level in factor.levels or [])
    return f"{factor.name}（{text}{' ' + factor.unit if factor.unit else ''}）"


def _new_factors(session: Session, project: Project, body: FactorsInput) -> list[Factor]:
    known = set(session.scalars(select(Factor.name).where(Factor.project_id == project.id)))
    for factor in body.factors:
        if factor.name in known:
            raise DOEError("DOE_CONFLICT", "專案中已有同名因子。", factor=factor.name)
        known.add(factor.name)
    return [projects.build_factor(project, factor) for factor in body.factors]


def _propose_factors(session: Session, project: Project, body: FactorsInput) -> Proposal:
    _new_factors(session, project, body)
    summary = "新增因子：" + "、".join(map(_describe, body.factors))
    return Proposal(summary, body.model_dump())


def _add_factors(session: Session, project: Project, body: dict[str, Any]):
    session.add_all(_new_factors(session, project, FactorsInput(**body)))
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError("DOE_CONFLICT", "專案中已有同名因子。") from exc
    return None, project_view(session, project)


def _propose_constraint(session: Session, project: Project, body: ConstraintCreate) -> Proposal:
    row = projects.build_constraint(session, project, body)
    label = parse_constraint(row.as_dict()).label
    return Proposal(f"新增限制：{label}", body.model_dump(), topic=label)


def _add_constraint(session: Session, project: Project, body: dict[str, Any]):
    key = public_id(Project, project.id)
    projects.create_constraint(key, ConstraintCreate(**body), session)
    return None, project_view(session, project)


def _propose_design(session: Session, project: Project, body: ProposeDesign) -> Proposal:
    _check_method(body.method)
    factors = designs._project_factors(session, project)
    if body.factor_names is not None:
        unknown = sorted(set(body.factor_names) - {factor["name"] for factor in factors})
        if unknown:
            raise DOEError("DOE_NOT_FOUND", "專案中沒有這些因子，請先提出新增。", factors=unknown)
        factors = [factor for factor in factors if factor["name"] in body.factor_names]
    request = DesignCreate(
        project_id=public_id(Project, project.id),
        method=body.method,
        factors=[FactorCreate(**factor) for factor in factors],
        design_options=body.design_options,
    )
    found = designs.preview_design(request, session)
    # Fixing the seed and the limits makes the saved design the one that was previewed.
    request.design_options = {**body.design_options, "random_seed": found.random_seed}
    request.constraints = [ConstraintCreate(**item) for item in found.constraints]
    method = METHODS[resolve_method(body.method)]
    names = "、".join(factor["name"] for factor in factors)
    return Proposal(
        f"建立{method}：{found.design_size} 次試驗，因子為{names}",
        request.model_dump(),
        notes=found.warnings,
        data={"design_size": found.design_size, "warnings": found.warnings},
    )


def _create_design(session: Session, project: Project, body: dict[str, Any]):
    key = designs.create_design(DesignCreate(**body), session).design_id
    return key, design_view(session, get_by_public_id(session, Design, key), False)


def _propose_analysis(session: Session, project: Project, body: ProposeAnalysis) -> Proposal:
    _in_project(session, project, Design, body.design_id)
    request = AnalysisCreate(**body.model_dump())
    row = analysis.build_analysis(request, session)
    request.age_days = row.age_days
    names = {
        "linear": "一次", "quadratic": "二次", "cubic": "三次", "special_cubic": "特殊三次",
    }
    interactions = "含" if body.model.include_interactions else "不含"
    return Proposal(
        f"分析 {body.design_id} 的「{body.response}」（{row.age_days:g} 天）："
        f"{names[body.model.type]}模型，{interactions}交互作用",
        request.model_dump(),
        topic=f"{body.design_id}/{body.response}/{row.age_days}",
    )


def _create_analysis(session: Session, project: Project, body: dict[str, Any]):
    key = analysis.create_analysis(AnalysisCreate(**body), session).analysis_id
    return key, analysis_view(session, get_by_public_id(session, Analysis, key))


def _propose_signal(session: Session, project: Project, body: ProposeSignal) -> Proposal:
    _in_project(session, project, Design, body.design_id)
    request = SignalCreate(**body.model_dump())
    row = signal.build_signal_analysis(request, session)
    request.age_days = row.age_days
    goal = {"larger": "望大", "smaller": "望小", "nominal": "望目"}[body.goal]
    return Proposal(
        f"{body.design_id} 的「{body.response}」（{row.age_days:g} 天）S/N 比分析：{goal}特性",
        request.model_dump(),
        notes=row.result["warnings"],
        topic=f"{body.design_id}/{body.response}/{row.age_days}",
    )


def _create_signal(session: Session, project: Project, body: dict[str, Any]):
    key = signal.create_signal_analysis(SignalCreate(**body), session).signal_id
    return key, signal_view(get_by_public_id(session, SignalAnalysis, key))


GOALS = {"maximize": "越高越好", "minimize": "越低越好", "target": "接近目標", "range": "符合範圍"}


def _goal(label: str, item: Criterion) -> str:
    limits = [
        f"{name} {value:g}"
        for name, value in (("低", item.low), ("目標", item.target), ("高", item.high))
        if value is not None
    ]
    formula = f"，公式 {item.formula}" if item.formula else ""
    return f"{label}{GOALS[item.goal]}（{'、'.join(limits)}{formula}）"


def _propose_optimization(session: Session, project: Project, body: ProposeOptimization) -> Proposal:
    _in_project(session, project, Design, body.design_id)
    request = OptimizationCreate(**body.model_dump())
    _, _, optimizer = optimization.prepare_optimizer(request, session)
    goals = "；".join(map(_goal, optimizer.labels, body.criteria))
    notes = [
        "因子範圍縮小：" + "、".join(body.factor_limits)
    ] if body.factor_limits else []
    return Proposal(
        f"最佳化 {body.design_id}：{goals}", request.model_dump(), notes, topic=body.design_id
    )


def _create_optimization(session: Session, project: Project, body: dict[str, Any]):
    key = optimization.create_optimization(OptimizationCreate(**body), session).optimization_id
    return key, optimization_view(session, get_by_public_id(session, Optimization, key))


def _propose_confirmation(session: Session, project: Project, body: ConfirmationCreate) -> Proposal:
    _in_project(session, project, Optimization, body.optimization_id)
    row = confirmations.build_confirmation(body, session)
    settings = "、".join(f"{name} {compact(value)}" for name, value in row.planned["settings"].items())
    # Store what was predicted from, not "the defaults".
    request = body.model_copy(update={"settings": row.planned["settings"], "batches": row.batches})
    return Proposal(
        f"為 {body.optimization_id} 建立確認試驗：{row.batches} 個獨立拌次，配比 {settings}",
        request.model_dump(),
        topic=body.optimization_id,
    )


def _create_confirmation(session: Session, project: Project, body: dict[str, Any]):
    key = confirmations.create_confirmation(ConfirmationCreate(**body), session).confirmation_id
    return key, confirmation_view(session, get_by_public_id(session, Confirmation, key))


def _check_quoted(session: Session, values: list[float]) -> None:
    missing = not_quoted(values, session.info["user_text"])
    if missing:
        raise DOEError(
            "DOE_INVALID_INPUT",
            "有數值不在使用者的訊息中，或使用次數比訊息中多。只能原樣填入使用者提供的實測值，"
            "不可換算、推估或補值；請向使用者確認並請其列出每個數值。",
            values=missing,
        )


def _propose_values(session: Session, project: Project, body: ProposeValues) -> Proposal:
    row = _in_project(session, project, Confirmation, body.confirmation_id)
    request = ConfirmationValueImport(analysis_id=body.analysis_id, rows=body.rows)
    confirmations.build_values(row, request, session)
    _check_quoted(session, [item.value for item in body.rows])
    batches: dict[str, list[str]] = {}
    for item in body.rows:
        batches.setdefault(item.batch, []).append(f"{item.specimen} = {item.value:.15g}")
    measured = get_by_public_id(session, Analysis, body.analysis_id)
    check = next(
        c for c in confirmations.confirmation_read(session, row).checks
        if c.analysis_id == body.analysis_id
    )
    return Proposal(
        f"登錄 {body.confirmation_id} 的實測值：{measured.response}（{measured.age_days:g} 天），"
        f"單位 {check.unit or '未記錄'}，{len(batches)} 個拌次共 {len(body.rows)} 筆",
        body.model_dump(),
        notes=[
            "以下是您在訊息中提供的數值，請逐一核對拌次、試體與單位。保存後只能更正，不能刪除。",
            *(f"拌次 {batch}：{'、'.join(items)}" for batch, items in batches.items()),
        ],
        topic=f"{body.confirmation_id}/{body.analysis_id}",
    )


def _add_values(session: Session, project: Project, body: dict[str, Any]):
    key = body["confirmation_id"]
    request = ConfirmationValueImport(analysis_id=body["analysis_id"], rows=body["rows"])
    confirmations.add_values(key, request, session)
    return key, confirmation_view(session, get_by_public_id(session, Confirmation, key))


def _propose_mixes(session: Session, project: Project, body: ProposeMixes) -> Proposal:
    row = _in_project(session, project, Confirmation, body.confirmation_id)
    planned = row.planned["settings"]
    given, notes = [], []
    for item in body.rows:
        filled = []
        for name, value in item.actual.items():
            plan = planned.get(name)
            # The assistant saw the plan rounded to six digits.
            if isinstance(plan, int | float) and compact(float(plan)) == compact(value):
                item.actual[name] = plan
                filled.append(name)
            else:
                given.append(value)
        text = "、".join(f"{name} {compact(value)}" for name, value in item.actual.items())
        same = f"（{'、'.join(filled)}與預定值相同）" if filled else ""
        notes.append(f"拌次 {item.batch}：{text}{same}")
    confirmations.build_mixes(row, ConfirmationMixImport(rows=body.rows), session)
    _check_quoted(session, given)
    return Proposal(
        f"登錄 {body.confirmation_id} 的實際配比：{len(body.rows)} 個拌次",
        body.model_dump(),
        notes=["請逐一核對；沒有提到的因子以預定值填入。保存後只能更正，不能刪除。", *notes],
        topic=body.confirmation_id,
    )


def _add_mixes(session: Session, project: Project, body: dict[str, Any]):
    key = body["confirmation_id"]
    confirmations.add_mixes(key, ConfirmationMixImport(rows=body["rows"]), session)
    return key, confirmation_view(session, get_by_public_id(session, Confirmation, key))


def _propose_report(session: Session, project: Project, body: ProposeReport) -> Proposal:
    _in_project(session, project, Design, body.design_id)
    title = f"，標題「{body.title}」" if body.title else ""
    return Proposal(
        f"產生 {body.design_id} 的 Word、PDF 與 HTML 報告{title}",
        ReportCreate(**body.model_dump()).model_dump(),
        topic=body.design_id,
    )


def _create_report(session: Session, project: Project, body: dict[str, Any]):
    report = reports.create_report(ReportCreate(**body), session)
    return report.report_id, {"report_id": report.report_id, "title": report.title}


PENDING = "只會建立待確認的提案，使用者按下確認後才執行。"
TOOLS = {
    tool.name: tool
    for tool in (
        Tool("load_skill", "載入一份 Skill 的作業規範。", SkillInput, _load_skill),
        Tool("get_project", "讀取目前專案的因子、限制與設計清單。", Nothing, _get_project),
        Tool(
            "get_design",
            "讀取設計的因子、量測進度，以及已有的分析、最佳化與確認試驗。",
            DesignInput, _get_design,
        ),
        Tool("get_analysis", "讀取保存的分析：統計結果與平台的固定規則解讀。",
             AnalysisInput, _get_analysis),
        Tool("get_signal_analysis", "讀取保存的 S/N 比分析（田口法）。", SignalInput, _get_signal),
        Tool("get_optimization", "讀取保存的最佳化結果。", OptimizationInput, _get_optimization),
        Tool("get_confirmation", "讀取確認試驗的預定配比、進度與判定。",
             ConfirmationInput, _get_confirmation),
        Tool("predict_settings", "用某次最佳化的模型預測其他因子組合。須給每個因子的實際值。",
             PredictInput, _predict),
        Tool("recommend_methods", "依固定規則排序十種 DOE 方法，列出理由、限制與排除原因。",
             RecommendInput, _recommend),
        Tool("preview_design", "產生設計但不保存，檢查試驗次數與警告。", PreviewInput, _preview),
        Tool("propose_factors", "提出要新增到專案的因子。" + PENDING,
             FactorsInput, _propose_factors, _add_factors),
        Tool(
            "propose_constraint",
            "提出因子之間的限制：low ≤ 各因子乘上倍數後的總和 ≤ high。因子須已在專案中。" + PENDING,
            ConstraintCreate, _propose_constraint, _add_constraint,
        ),
        Tool("propose_design", "提出要建立的實驗設計。" + PENDING,
             ProposeDesign, _propose_design, _create_design),
        Tool("propose_analysis", "提出要執行的統計分析。" + PENDING,
             ProposeAnalysis, _propose_analysis, _create_analysis),
        Tool("propose_signal_analysis", "提出要執行的 S/N 比分析（田口、全因子、部分因子）。" + PENDING,
             ProposeSignal, _propose_signal, _create_signal),
        Tool("propose_optimization", "提出要執行的最佳化。" + PENDING,
             ProposeOptimization, _propose_optimization, _create_optimization),
        Tool(
            "propose_confirmation",
            "提出要建立的確認試驗。省略 settings 與 batches 時採用最佳化的建議解與設定。" + PENDING,
            ConfirmationCreate, _propose_confirmation, _create_confirmation,
        ),
        Tool(
            "propose_confirmation_values",
            "提出要登錄的確認試驗實測值。每個數值都必須出現在使用者的訊息中，平台會核對。" + PENDING,
            ProposeValues, _propose_values, _add_values,
        ),
        Tool(
            "propose_confirmation_mixes",
            "提出要登錄的確認試驗實際配比，與預定不同的數值必須出現在使用者的訊息中。" + PENDING,
            ProposeMixes, _propose_mixes, _add_mixes,
        ),
        Tool("propose_report", "提出要產生的 Word、PDF 與 HTML 報告，內容為該設計最新的紀錄。" + PENDING,
             ProposeReport, _propose_report, _create_report),
    )
}


def run_tool(session: Session, project: Project, name: str, given: Any) -> Reading | Proposal:
    """Run one call. Every refusal is a DOEError the assistant can read and correct."""
    tool = TOOLS.get(name)
    if tool is None:
        raise DOEError("DOE_NOT_FOUND", "沒有這個工具。", tool=name)
    try:
        body = tool.model.model_validate(given)
        return tool.run(session, project, body)
    except ValidationError as exc:
        errors = [
            {"field": ".".join(map(str, item["loc"])), "reason": item["msg"]}
            for item in exc.errors()
        ]
        raise DOEError("DOE_INVALID_INPUT", "工具輸入格式錯誤。", errors=errors) from exc
