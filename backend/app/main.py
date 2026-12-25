from fastapi import FastAPI
from app.api.routes import router

app = FastAPI(
    title="DOE Engineering Platform API",
    version="0.1.0",
    description="工程材料實驗設計與統計分析平台 API",
)
app.include_router(router, prefix="/api/v1")


@app.get("/", tags=["system"])
def root():
    return {"service": "DOE Engineering Platform", "version": "0.1.0"}
