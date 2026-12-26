from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import install_error_handlers
from app.api.routes import router
from app.db.session import init_db
from app.schemas.error import ErrorResponse


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="DOE Engineering Platform API",
    version="0.1.0",
    description="工程材料實驗設計與統計分析平台 API",
    lifespan=lifespan,
)
install_error_handlers(app)
app.include_router(
    router,
    prefix="/api/v1",
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 422)},
)


@app.get("/", tags=["system"])
def root():
    return {"service": "DOE Engineering Platform", "version": "0.1.0"}
