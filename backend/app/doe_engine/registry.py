from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.box_behnken import BoxBehnkenEngine
from app.doe_engine.central_composite import CentralCompositeEngine
from app.doe_engine.errors import DOEError
from app.doe_engine.full_factorial import FullFactorialEngine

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
    for engine in (FullFactorialEngine(), BoxBehnkenEngine(), CentralCompositeEngine())
}

# Method names used by the SRS API examples.
_ALIASES = {"bbd": "D09", "ccd": "D10"} | {name: key for key, name in METHODS.items()}


def list_methods():
    return [
        {"id": key, "module": value, "status": "available" if key in ENGINES else "planned"}
        for key, value in METHODS.items()
    ]


def generate_design(method: str, request: DesignRequest) -> DesignResult:
    """Generate a design by method ID ("D10"), module name or SRS alias ("ccd")."""
    engine = ENGINES.get(_ALIASES.get(method, method))
    if engine is None:
        raise DOEError("DOE_METHOD_NOT_SUPPORTED", "不支援或尚未實作的設計方法。", method=method)
    return engine.generate(request)
