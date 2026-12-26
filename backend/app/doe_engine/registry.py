from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.box_behnken import BoxBehnkenEngine
from app.doe_engine.central_composite import CentralCompositeEngine
from app.doe_engine.errors import DOEError
from app.doe_engine.fractional_factorial import FractionalFactorialEngine
from app.doe_engine.full_factorial import FullFactorialEngine
from app.doe_engine.mixture import MixtureEngine
from app.doe_engine.optimal import PolynomialRegressionEngine
from app.doe_engine.orthogonal_regression import OrthogonalRegressionEngine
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
    )
}

# Method names used by the SRS API examples.
_ALIASES = {"bbd": "D09", "ccd": "D10"} | {name: key for key, name in METHODS.items()}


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
    return ENGINES[resolve_method(method)].generate(request)
