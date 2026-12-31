import hashlib
from typing import Any

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.api.confirmations import confirmation_read
from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.api.mixes import list_mixes
from app.api.optimization import optimization_read
from app.api.outdated import outdated_notes
from app.db.base import as_utc, utc_now
from app.doe_engine.errors import DOEError
from app.models import (
    Analysis,
    Confirmation,
    Design,
    Optimization,
    Project,
    Report,
    ReportFile,
    SignalAnalysis,
    User,
)
from app.reporting.content import STATUS, Measurement, ReportData, age
from app.reporting.content import Report as ReportContent
from app.reporting.pdf import render_pdf
from app.reporting.web import render_web
from app.reporting.word import render_word
from app.schemas.report import ReportCreate, ReportFileRead, ReportFormat, ReportRead
from app.services.responses import fetch, responses_query

router = APIRouter(prefix="/reports", tags=["reports"])

_MEDIA = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "html": "text/html; charset=utf-8",
}


def _read(row: Report) -> ReportRead:
    return ReportRead(
        report_id=public_id(Report, row.id),
        design_id=public_id(Design, row.design_id),
        title=row.title,
        created_at=as_utc(row.created_at),
        created_by=row.author,
        files=[
            ReportFileRead(format=file.format, size=file.size, sha256=file.sha256)
            for file in row.files
        ],
        **row.contents,
    )


def _all(session: SessionDep, model: type, design: Design) -> dict[str, Any]:
    query = select(model).where(model.design_id == design.id).order_by(model.id)
    return {public_id(model, row.id): row for row in session.scalars(query)}


def _choose(
    available: dict[str, Any], wanted: list[str] | None, default: list[str]
) -> dict[str, Any]:
    keys = default if wanted is None else wanted
    unknown = sorted(set(keys) - set(available))
    if unknown:
        raise DOEError("DOE_INVALID_INPUT", "此設計沒有這些紀錄。", ids=unknown)
    return {key: row for key, row in available.items() if key in keys}


def _measurements(session: SessionDep, design: Design) -> list[Measurement]:
    rows = fetch(session, responses_query(design, include_superseded=True))
    # Rows are ordered by specimen and then age of the record, so the last version wins.
    latest = {(r.specimen.id, r.response.name, r.response.age_days): r.response.id for r in rows}
    return [
        Measurement(
            name=row.response.name,
            age_days=row.response.age_days,
            unit=row.response.unit,
            run_order=row.run.run_order,
            batch=row.batch.label,
            specimen=row.specimen.label,
            value=row.response.value,
            version=row.response.version,
            superseded=row.response.id
            != latest[row.specimen.id, row.response.name, row.response.age_days],
            reason=row.response.correction_reason,
            created_at=as_utc(row.response.created_at),
            created_by=row.response.author,
        )
        for row in rows
    ]


@router.post("", status_code=201)
def create_report(body: ReportCreate, session: SessionDep) -> ReportRead:
    """Issue a report as Word, PDF and HTML. It is stored and does not follow later changes."""
    design = get_by_public_id(session, Design, body.design_id)
    project = session.get(Project, design.project_id)

    every_analysis = _all(session, Analysis, design)
    newest = {(row.response, row.age_days): key for key, row in every_analysis.items()}
    every_optimization = _all(session, Optimization, design)
    optimizations = _choose(
        every_optimization, body.optimization_ids, list(every_optimization)[-1:]
    )
    every_confirmation = _all(session, Confirmation, design)
    chosen = {row.id for row in optimizations.values()}
    confirmations = _choose(
        every_confirmation,
        body.confirmation_ids,
        [key for key, row in every_confirmation.items() if row.optimization_id in chosen],
    )
    analyses = _choose(every_analysis, body.analysis_ids, list(newest.values()))
    # An optimization or confirmation cannot be judged without the models behind it.
    bases = {row.optimization_id for row in confirmations.values()} | chosen
    needed = {
        criterion["analysis_id"]
        for row in every_optimization.values()
        if row.id in bases
        for criterion in row.request["criteria"]
    }
    analyses = {k: row for k, row in every_analysis.items() if k in analyses or k in needed}

    every_signal = _all(session, SignalAnalysis, design)
    latest = {(row.response, row.age_days): key for key, row in every_signal.items()}
    signals = _choose(every_signal, body.signal_ids, list(latest.values()))

    reads = {key: confirmation_read(session, row) for key, row in every_confirmation.items()}
    # Readers should know what was left out, above all tests that failed.
    omitted = [
        f"另有「{row.response}（{age(row.age_days)}）」的分析 {key} 未納入本報告。"
        for key, row in every_analysis.items()
        if key not in analyses
    ]
    omitted += [
        f"另有「{row.response}（{age(row.age_days)}）」的 S/N 比分析 {key} 未納入本報告。"
        for key, row in every_signal.items()
        if key not in signals
    ]
    omitted += [
        f"另有最佳化 {key} 未納入本報告。"
        for key in every_optimization
        if key not in optimizations
    ]
    omitted += [
        f"另有確認試驗 {key}（{STATUS[reads[key].status]}）未納入本報告。"
        for key in every_confirmation
        if key not in confirmations
    ]

    created_at = utc_now()
    title = body.title or f"{project.name[:180]} 實驗設計與分析報告"
    author = session.get(User, session.info["actor"].user_id).display_name
    content = ReportContent(
        ReportData(
            project=project,
            design=design,
            ids={
                "project": public_id(Project, project.id),
                "design": public_id(Design, design.id),
            },
            author=author,
            created_at=created_at,
            title=title,
            organization=body.organization,
            notes=body.notes,
            measurements=_measurements(session, design),
            mixes=list_mixes(body.design_id, session, include_superseded=True),
            analyses=analyses,
            signals=signals,
            optimizations=[optimization_read(row) for row in optimizations.values()],
            confirmations=[reads[key] for key in confirmations],
            outdated={
                key: notes for key, notes in outdated_notes(
                    session, design, analyses | signals
                ).items()
                if notes
            },
            omitted=omitted,
        )
    ).build()

    row = Report(
        design_id=design.id,
        created_at=created_at,
        title=title,
        contents={
            "analysis_ids": list(analyses),
            "signal_ids": list(signals),
            "optimization_ids": list(optimizations),
            "confirmation_ids": list(confirmations),
        },
    )
    session.add(row)
    session.flush()  # the files show the report number
    code = public_id(Report, row.id)
    for kind, render in (("docx", render_word), ("pdf", render_pdf), ("html", render_web)):
        file = render(content, code)
        session.add(
            ReportFile(
                report_id=row.id,
                format=kind,
                size=len(file),
                sha256=hashlib.sha256(file).hexdigest(),
                content=file,
            )
        )
    session.commit()
    return _read(row)


@router.get("")
def list_reports(
    design_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[ReportRead]:
    design = get_by_public_id(session, Design, design_id)
    query = select(Report).where(Report.design_id == design.id).order_by(Report.id)
    return [_read(row) for row in session.scalars(query.limit(limit).offset(offset))]


@router.get("/{report_id}")
def get_report(report_id: str, session: SessionDep) -> ReportRead:
    return _read(get_by_public_id(session, Report, report_id))


@router.get("/{report_id}/files/{format}", response_class=Response)
def download_report(report_id: str, format: ReportFormat, session: SessionDep) -> Response:
    row = get_by_public_id(session, Report, report_id)
    file = next((file for file in row.files if file.format == format), None)
    if file is None:  # reports issued before the format existed
        raise DOEError("DOE_NOT_FOUND", "這份報告沒有此格式，請重新產生報告。")
    return Response(
        file.content,
        media_type=_MEDIA[format],
        headers={"Content-Disposition": f'attachment; filename="{report_id}.{format}"'},
    )
