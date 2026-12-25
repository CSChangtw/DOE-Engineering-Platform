from fastapi import APIRouter

router = APIRouter()


@router.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": "doe-api"}


@router.get("/capabilities", tags=["system"])
def capabilities():
    return {
        "stage": "phase-1-scaffold",
        "design_methods": [
            "D01_full_factorial",
            "D02_fractional_factorial",
            "D03_taguchi",
            "D04_orthogonal_regression",
            "D05_polynomial_regression",
            "D06_mixture",
            "D07_uniform",
            "D08_rsm",
            "D09_box_behnken",
            "D10_central_composite",
        ],
        "implementation_status": "interfaces_only",
    }
