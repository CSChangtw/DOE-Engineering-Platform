from fastapi import APIRouter

from app.api import (
    analysis,
    auth,
    confirmations,
    designs,
    experiments,
    mixes,
    optimization,
    projects,
    reports,
    responses,
    system,
    users,
)
from app.doe_engine.registry import list_methods

router = APIRouter()
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(projects.router)
router.include_router(designs.router)
router.include_router(experiments.router)
router.include_router(responses.router)
router.include_router(mixes.router)
router.include_router(analysis.router)
router.include_router(optimization.router)
router.include_router(confirmations.router)
router.include_router(reports.router)
router.include_router(system.router)


@router.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": "doe-api"}


@router.get("/capabilities", tags=["system"])
def capabilities():
    methods = list_methods()
    return {
        "stage": "phase-2-core-engines",
        "design_methods": [f"{m['id']}_{m['module']}" for m in methods],
        "available_methods": [m["id"] for m in methods if m["status"] == "available"],
        "implementation_status": "partial",
    }


@router.get("/doe/methods", tags=["designs"])
def doe_methods() -> list[dict[str, str]]:
    return list_methods()
