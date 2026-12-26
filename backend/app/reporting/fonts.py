"""Fonts for PDF files and charts. Word files use the reader's own fonts."""

import os
from functools import cache
from pathlib import Path

import matplotlib

from app.doe_engine.errors import DOEError

# The first one found is used; the Docker image installs the first.
_CHINESE = (
    "/usr/share/fonts/truetype/cwtex/cwyen.ttf",
    "C:/Windows/Fonts/msjh.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
)
_RARE = "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"


@cache
def font_files() -> list[str]:
    """A Chinese font, then fonts for characters it lacks."""
    configured = os.getenv("REPORT_FONT")
    candidates = (configured,) if configured else (*_CHINESE, _RARE)
    chinese = next((path for path in candidates if Path(path).is_file()), None)
    if chinese is None:
        raise DOEError(
            "DOE_NOT_CONFIGURED",
            "伺服器沒有可用的中文字型，無法產生報告。請安裝字型或設定 REPORT_FONT，"
            "見 documentation/REPORTS.md。",
        )
    symbols = Path(matplotlib.get_data_path(), "fonts/ttf/DejaVuSans.ttf")
    rare = [_RARE] if Path(_RARE).is_file() and chinese != _RARE else []
    return [chinese, *rare, str(symbols)]
