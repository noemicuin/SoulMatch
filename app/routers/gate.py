"""Login page for the site-wide password gate, and the health check used by the host."""

from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.services import gate

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))
templates.env.autoescape = True


def _client_ip(request: Request) -> str:
    return request.headers.get("fly-client-ip") or (request.client.host if request.client else "unknown")


def _page(request: Request, next_url: str, error: str = "", status_code: int = 200) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "gate.html", {"next_url": next_url, "error": error}, status_code=status_code
    )


@router.get("/healthz")
def healthz() -> dict[str, bool]:
    return {"ok": True}


@router.get("/gate-login", response_class=HTMLResponse)
def gate_form(request: Request, next: str = "/"):
    if not get_settings().site_password:
        return RedirectResponse("/", status_code=303)
    return _page(request, gate.safe_next(next))


@router.post("/gate-login", response_class=HTMLResponse)
def gate_submit(request: Request, password: str = Form(""), next: str = Form("/")):
    settings = get_settings()
    if not settings.site_password:
        return RedirectResponse("/", status_code=303)
    target = gate.safe_next(next)
    ip = _client_ip(request)
    if gate.is_locked(ip):
        return _page(request, target, "Too many wrong attempts. Try again in 15 minutes.", 429)
    if not gate.password_ok(password):
        gate.record_failure(ip)
        return _page(request, target, "Wrong password.", 401)
    gate.clear_failures(ip)
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(
        gate.GATE_COOKIE,
        gate.make_token(),
        max_age=gate.GATE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return response
