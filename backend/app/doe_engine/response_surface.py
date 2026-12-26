"""D08 response surface methodology: the design for either stage of the search.

First order: a two-level design with center points, to find the direction of improvement and
check for curvature. Second order: a central composite or Box-Behnken design near the optimum.
"""

from app.doe_engine import central_composite
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.box_behnken import BoxBehnkenEngine
from app.doe_engine.central_composite import CentralCompositeEngine
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import check_names, parse_continuous
from app.doe_engine.fractional_factorial import default_fraction, two_level_design
from app.doe_engine.options import COMMON_OPTIONS, check_known, get_choice, get_int


class ResponseSurfaceEngine(DesignEngine):
    method_id = "D08"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        check_known(options, {"stage", "design", "center_points", "fraction", "scaling"})
        stage = get_choice(options, "stage", "second_order", ("first_order", "second_order"))
        check_names(request.factors, minimum=2, maximum=8)
        for factor in request.factors:
            parse_continuous(factor)
        k = len(request.factors)
        if stage == "first_order":
            self._reject(options, {"design", "scaling"}, "第一階段設計")
            fraction = get_int(options, "fraction", 0 if k <= 3 else default_fraction(k), 0)
            center_points = get_int(options, "center_points", 4, 0)
            result = two_level_design(self.method_id, request, fraction, center_points)
            if not center_points:
                result.metadata["warnings"].append("沒有中心點，無法判斷是否有曲率。")
            clear = result.metadata.get("resolution", 5) >= 5
            result.metadata |= {
                "stage": stage,
                "suggested_model": {"type": "linear", "include_interactions": clear},
            }
            return result

        kind = get_choice(options, "design", "ccd", ("ccd", "ccd_face", "bbd"))
        chosen = {key: options[key] for key in COMMON_OPTIONS & options.keys()}
        if kind == "bbd":
            self._reject(options, {"fraction", "scaling"}, "Box-Behnken 設計")
            engine: DesignEngine = BoxBehnkenEngine()
            chosen["center_points"] = get_int(options, "center_points", 3, 0)
        else:
            engine = CentralCompositeEngine()
            chosen |= {
                "center_points": get_int(options, "center_points", 5, 0),
                "alpha": "face" if kind == "ccd_face" else "rotatable",
                "fraction": options.get("fraction", central_composite.default_fraction(k)),
                "scaling": options.get("scaling", "circumscribed"),
            }
        result = engine.generate(DesignRequest(request.factors, chosen, request.random_seed))
        result.method_id = self.method_id
        result.metadata |= {
            "stage": stage,
            "design": kind,
            "suggested_model": {"type": "quadratic", "include_interactions": True},
        }
        return result

    @staticmethod
    def _reject(options: dict, names: set[str], what: str) -> None:
        unused = sorted(names & options.keys())
        if unused:
            raise DOEError("DOE_INVALID_INPUT", f"{what}不使用這些選項。", options=unused)
