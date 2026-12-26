from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.agents import skills
from app.agents.master_agent import recover_interrupted
from app.api.errors import install_error_handlers
from app.api.routes import router
from app.db.session import engine, init_db
from app.schemas.error import ErrorResponse


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    skills.register(engine)
    recover_interrupted(engine)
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
