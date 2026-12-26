from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import backup
from app.api.access import require_admin
from app.api.deps import SessionDep

router = APIRouter(prefix="/system", tags=["system"])


class BackupStatus(BaseModel):
    configured: bool = Field(description="此伺服器是否設定了自動備份")
    healthy: bool = Field(description="最近一天內有通過檢查的備份，且最後一次沒有失敗")
    count: int
    last: datetime | None
    size: int | None
    error: str | None


@router.get("/backup")
def backup_status(session: SessionDep) -> BackupStatus:
    require_admin(session)
    directory = backup.backup_dir()
    if directory is None:
        return BackupStatus(
            configured=False, healthy=False, count=0, last=None, size=None, error=None
        )
    return BackupStatus(configured=True, **backup.status(directory))
