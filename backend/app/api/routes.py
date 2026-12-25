from fastapi import APIRouter

from app.doe_engine.registry import list_methods

router = APIRouter()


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
