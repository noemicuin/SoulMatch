import importlib
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings

BASE_DIR = Path(__file__).resolve().parent
PERSONAS_PATH = BASE_DIR.parent / "data" / "personas.json"

ROUTER_MODULES = ["gate", "session", "profile", "feed", "matches", "pages", "bot_chat_ws", "couple_chat"]

# Jinja2Templates uses autoescape for HTML templates by default; keep it explicit.
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.autoescape = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()  # fail fast on missing required config
    models = importlib.import_module("app.models")
    models.create_db_and_tables()
    importlib.import_module("app.services.seeder").seed_personas(PERSONAS_PATH)
    importlib.import_module("app.services.recovery").recover_all()
    yield


def create_app() -> FastAPI:
    get_settings()  # stop startup with an error naming any missing value
    app = FastAPI(title="SoulMatch", lifespan=lifespan)
    gate_module = importlib.import_module("app.services.gate")
    app.add_middleware(gate_module.SiteGate)
    # Uploaded profile photos. Mounted first so it takes precedence over /static.
    uploads = importlib.import_module("app.services.uploads")
    app.mount("/static/uploads", StaticFiles(directory=str(uploads.upload_dir())), name="uploads")
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    for name in ROUTER_MODULES:
        # A missing router module or missing `router` attribute is a hard error.
        module = importlib.import_module(f"app.routers.{name}")
        app.include_router(module.router)
    return app


app = create_app()
