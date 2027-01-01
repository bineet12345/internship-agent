import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import BACKEND_DIR, get_config
from .db import init_db
from .forms.agent import recover
from .routers import applications, auth, jobs, profile, system
from .services import scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("apscheduler").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    recover()
    if get_config().enable_scheduler:
        scheduler.start()
    yield
    if scheduler.scheduler.running:
        scheduler.scheduler.shutdown(wait=False)


app = FastAPI(title="Internship Application Agent", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    # Other websites cannot send this header without permission, which blocks cross-site requests.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "internship-agent":
        return JSONResponse({"detail": "Request refused."}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(TrustedHostMiddleware, allowed_hosts=[h.strip() for h in get_config().allowed_hosts.split(",")])


@app.exception_handler(RequestValidationError)
async def invalid(_, exc: RequestValidationError):
    e = exc.errors()[0]
    field = str(e["loc"][-1]).replace("_", " ")
    return JSONResponse({"detail": f"{field.capitalize()}: {e['msg'].removeprefix('Value error, ')}"}, 422)


app.include_router(auth.router)
for r in (profile.router, jobs.router, applications.router, system.router):
    app.include_router(r, dependencies=[Depends(auth.require_user)])

web = BACKEND_DIR.parent / "frontend" / "out"
if web.exists():
    app.mount("/", StaticFiles(directory=web, html=True), name="web")
