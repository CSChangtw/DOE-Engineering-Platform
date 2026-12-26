"""Whether stored analyses still reflect the recorded data."""

from sqlalchemy.orm import Session

from app.api.ids import public_id
from app.models import Analysis, BatchMix, Design, ResponseValue, SignalAnalysis
from app.services.mixes import design_mixes
from app.services.responses import fetch, responses_query


def outdated_notes(
    session: Session, design: Design, analyses: dict[str, Analysis | SignalAnalysis]
) -> dict[str, list[str]]:
    """What changed after each analysis, by its public ID."""
    current: dict[tuple[str, float], set[str]] = {}
    for row in fetch(session, responses_query(design)):
        key = (row.response.name, row.response.age_days)
        current.setdefault(key, set()).add(public_id(ResponseValue, row.response.id))
    mixes = {
        (run.run_order, batch.label): public_id(BatchMix, mix.id)
        for mix, batch, run in design_mixes(session, design)
    }
    notes = {}
    for key, analysis in analyses.items():
        notes[key] = []
        now = current.get((analysis.response, analysis.age_days), set())
        used = {s["response_id"] for row in analysis.data for s in row["specimens"]}
        excluded = {item["response_id"] for item in analysis.request["exclude"]}
        if (used | excluded) - now:
            notes[key].append("所用的數據後來有更正，請重新分析")
        elif now - used - excluded:
            notes[key].append("分析後又新增了數據，請重新分析")
        if analysis.request.get("use_actual_settings", True) and any(
            mixes.get((row["run_order"], row["batch"])) != row.get("mix_id")
            for row in analysis.data
        ):
            notes[key].append("分析後，實際配比有新增或更正，請重新分析")
    return notes
