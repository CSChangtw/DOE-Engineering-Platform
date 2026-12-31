from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.box_behnken import BoxBehnkenEngine
from app.doe_engine.central_composite import CentralCompositeEngine
from app.doe_engine.constraints import MAX_CONSTRAINTS, feasible, select
from app.doe_engine.errors import DOEError
from app.doe_engine.fractional_factorial import FractionalFactorialEngine
from app.doe_engine.full_factorial import FullFactorialEngine
from app.doe_engine.mixture import MixtureEngine
from app.doe_engine.optimal import PolynomialRegressionEngine
from app.doe_engine.orthogonal_regression import OrthogonalRegressionEngine
from app.doe_engine.recorded import RecordedEngine
from app.doe_engine.response_surface import ResponseSurfaceEngine
from app.doe_engine.taguchi import TaguchiEngine
from app.doe_engine.uniform import UniformEngine

METHODS = {
    "D01": "full_factorial",
    "D02": "fractional_factorial",
    "D03": "taguchi",
    "D04": "orthogonal_regression",
    "D05": "polynomial_regression",
    "D06": "mixture",
    "D07": "uniform",
    "D08": "rsm",
    "D09": "box_behnken",
    "D10": "central_composite",
}
# Runs entered by the user. Not one of the design methods: nothing is generated.
RECORDED = "D00"
NAMES = {RECORDED: "recorded"} | METHODS

ENGINES: dict[str, DesignEngine] = {
    engine.method_id: engine
    for engine in (
        FullFactorialEngine(),
        FractionalFactorialEngine(),
        TaguchiEngine(),
        OrthogonalRegressionEngine(),
        PolynomialRegressionEngine(),
        MixtureEngine(),
        UniformEngine(),
        ResponseSurfaceEngine(),
        BoxBehnkenEngine(),
        CentralCompositeEngine(),
        RecordedEngine(),
    )
}

# Method names used by the SRS API examples.
_ALIASES = {"bbd": "D09", "ccd": "D10"} | {name: key for key, name in NAMES.items()}


def list_methods():
    return [
        {"id": key, "module": value, "status": "available" if key in ENGINES else "planned"}
        for key, value in METHODS.items()
    ]


def resolve_method(method: str) -> str:
    """Return the method ID for an ID ("D10"), module name or SRS alias ("ccd")."""
    method_id = _ALIASES.get(method, method)
    if method_id not in ENGINES:
        raise DOEError("DOE_METHOD_NOT_SUPPORTED", "不支援或尚未實作的設計方法。", method=method)
    return method_id


def generate_design(method: str, request: DesignRequest) -> DesignResult:
    """Generate a design of which every run meets the constraints, or refuse.

    D05, D06 and D07 choose their points inside the constraints. The points of the other methods
    are fixed; leaving some out would destroy the properties the method is used for.
    Recorded runs are facts, so those outside the limits are only pointed out.
    """
    engine = ENGINES[resolve_method(method)]
    if len(request.constraints) > MAX_CONSTRAINTS:
        raise DOEError(
            "DOE_INVALID_INPUT", "限制過多。",
            count=len(request.constraints), limit=MAX_CONSTRAINTS,
        )
    result = engine.generate(request)
    active, warnings = select(request.constraints, [f["name"] for f in request.factors])
    if active:
        points = {tuple(run["actual"].items()): run["actual"] for run in result.runs}.values()
        bad = [point for point in points if not feasible(active, point)]
        broken = [c.label for c in active if not all(c.holds(point) for point in bad)]
        if bad and engine.method_id == RECORDED:
            warnings.append(
                f"有 {len(bad)} 種登錄的組合不符合限制「{'」「'.join(broken)}」；"
                "反應曲面與最佳化只考慮符合限制的範圍。"
            )
            result.metadata["outside_constraints"] = len(bad)
        elif bad:
            raise DOEError(
                "DOE_INFEASIBLE_DESIGN",
                f"有 {len(bad)} 種試驗組合不符合限制「{'」「'.join(broken)}」，"
                "而此方法的試驗點不能移動。"
                + (
                    "請改用極端頂點設計。"
                    if engine.method_id == "D06"
                    else "請改用多項式迴歸設計或均勻設計，或縮小因子的水準範圍。"
                ),
                example="、".join(
                    f"{name} {value:.6g}" if not isinstance(value, str) else f"{name} {value}"
                    for name, value in bad[0].items()
                ),
            )
        result.metadata["constraints"] = [constraint.as_dict() for constraint in active]
    result.metadata["warnings"] = [*warnings, *result.metadata["warnings"]]
    return result
