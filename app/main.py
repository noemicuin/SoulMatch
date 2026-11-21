import importlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
PERSONAS_PATH = BASE_DIR.parent / "data" / "personas.json"

ROUTER_MODULES = ["session", "profile", "feed", "matches", "pages", "partner", "bot_chat_ws"]

# Jinja2Templates uses autoescape for HTML templates by default; keep it explicit.
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.autoescape = True


def _optional_import(name: str):
    """Import an app module; tolerate it not existing yet (created in later setup tasks)."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name == name:
            logger.warning("Module %s not available yet; skipping", name)
            return None
        raise


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()  # fail fast on missing required config
    models = _optional_import("app.models")
    if models is not None:
        models.create_db_and_tables()
    seeder = _optional_import("app.services.seeder")
    if seeder is not None:
        seeder.seed_personas(PERSONAS_PATH)
    yield


def create_app() -> FastAPI:
    get_settings()  # stop startup with an error naming any missing value
    app = FastAPI(title="SoulMatch", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    for name in ROUTER_MODULES:
        module = _optional_import(f"app.routers.{name}")
        if module is not None and hasattr(module, "router"):
            app.include_router(module.router)
    return app


app = create_app()
