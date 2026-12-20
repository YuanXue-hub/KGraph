import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import FileResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

from api.extraction import router as extraction_router
from api.evaluation import router as evaluation_router
from api.kos import router as kos_router
from api.dl import router as dl_router
from api.train import router as train_router
from api.chat_agent import router as chat_agent_router
from api.splitter import router as splitter_router
from api.graph_path import router as graph_path_router
from core.agent_tools import _Neo4jToolContext
from core.graph_path import _GraphPathContext
from core.graph_writer import GraphWriter
from core.llm_client import LLMClient
from utils.config_loader import load_config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = load_config()
    app.state.config = config
    app.state.llm_client = LLMClient(config)
    app.state.graph_writer = GraphWriter(config)
    _Neo4jToolContext.init(config)
    _GraphPathContext.init(config)
    try:
        yield
    finally:
        app.state.graph_writer.close()
        _Neo4jToolContext.close()
        _GraphPathContext.close()


app = FastAPI(title="KGraph Knowledge Extraction Backend", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/kgraph-mark.svg", include_in_schema=False)
@app.get("/favicon.svg", include_in_schema=False)
def favicon_svg():
    return FileResponse(os.path.join(BASE_DIR, "static", "kgraph-mark.svg"), media_type="image/svg+xml")


@app.get("/kgraph-mark.ico", include_in_schema=False)
@app.get("/favicon.ico", include_in_schema=False)
def favicon_ico():
    return FileResponse(os.path.join(BASE_DIR, "static", "kgraph-mark.ico"), media_type="image/x-icon")


@app.get("/docs", include_in_schema=False)
def custom_swagger_ui_html():
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=app.title + " - Swagger UI",
        swagger_favicon_url="/kgraph-mark.svg?v=3",
    )


@app.get("/redoc", include_in_schema=False)
def custom_redoc_html():
    return get_redoc_html(
        openapi_url=app.openapi_url,
        title=app.title + " - ReDoc",
        redoc_favicon_url="/kgraph-mark.svg?v=3",
    )

# CORS 允许所有来源
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(extraction_router)
app.include_router(evaluation_router)
app.include_router(kos_router)
app.include_router(dl_router)
app.include_router(train_router)
app.include_router(chat_agent_router)
app.include_router(splitter_router)
app.include_router(graph_path_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
