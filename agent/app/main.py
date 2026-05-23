"""
JobsmaticAI — Local Agent entry point.
Behaviour is fully controlled by config.py:
  - local mode:  HTTPS on 127.0.0.1:7432, mTLS enabled
  - cloud mode:  HTTP on 0.0.0.0:7432, mTLS disabled (reverse proxy handles TLS)
"""
import logging
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.db.database import init_db
from app.scheduler.runner import start_scheduler, shutdown_scheduler

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
log = logging.getLogger("jobsmaticai")


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info(f"JobsmaticAI v{settings.AGENT_VERSION} starting — "
             f"mode={settings.DEPLOYMENT_MODE} db={settings.DB_BACKEND} "
             f"ai={settings.AI_PROVIDER}")

    # Generate mTLS certs only in local mode
    if settings.MTLS_ENABLED:
        from app.security.mtls import generate_certs_if_missing
        generate_certs_if_missing()

    await init_db()
    await start_scheduler()

    host = settings.AGENT_HOST
    port = settings.AGENT_PORT
    proto = "https" if settings.MTLS_ENABLED else "http"
    log.info(f"Agent ready at {proto}://{host}:{port}")
    yield

    await shutdown_scheduler()
    log.info("Agent shut down cleanly")


# Allowed origins: jobsmaticai.com + localhost in dev
ALLOWED_ORIGINS = [
    f"https://app.{settings.DOMAIN}",
    f"https://{settings.DOMAIN}",
]
if settings.DEV_MODE or settings.is_cloud():
    ALLOWED_ORIGINS += ["http://localhost:3000", "http://127.0.0.1:3000"]

app = FastAPI(
    title="JobsmaticAI Agent",
    version=settings.AGENT_VERSION,
    docs_url="/docs" if settings.DEV_MODE else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── mTLS middleware (local mode only) ─────────────────────────────────────────
@app.middleware("http")
async def mtls_middleware(request: Request, call_next):
    if request.url.path == "/health":
        return await call_next(request)
    if settings.MTLS_ENABLED and not settings.DEV_MODE:
        from app.security.mtls import verify_client_cert
        cert = request.scope.get("ssl_object")
        if not verify_client_cert(cert):
            raise HTTPException(403, "Invalid or missing client certificate")
    return await call_next(request)


# ── Rate limit middleware ─────────────────────────────────────────────────────
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path not in ("/health", "/docs"):
        from app.ratelimit.limiter import check_api_rate_limit
        allowed = await check_api_rate_limit(key=request.client.host or "global")
        if not allowed:
            return JSONResponse({"detail": "Rate limit exceeded — try again in 60 seconds"}, 429)
    return await call_next(request)


# ── Routers ───────────────────────────────────────────────────────────────────
from app.api.profiles  import router as profiles_router
from app.api.chat      import router as chat_router
from app.api.dashboard import router as dashboard_router
from app.api.endpoints import router_settings, router_jobs, router_apply

app.include_router(profiles_router,  prefix="/profiles",  tags=["profiles"])
app.include_router(chat_router,       prefix="/chat",      tags=["chat"])
app.include_router(dashboard_router, prefix="/dashboard", tags=["dashboard"])
app.include_router(router_settings,  prefix="/settings",  tags=["settings"])
app.include_router(router_jobs,      prefix="/jobs",      tags=["jobs"])
app.include_router(router_apply,     prefix="/apply",     tags=["apply"])


# ── Health & system ───────────────────────────────────────────────────────────
@app.get("/health", tags=["system"])
async def health():
    return {
        "status":          "ok",
        "version":         settings.AGENT_VERSION,
        "deployment_mode": settings.DEPLOYMENT_MODE,
        "ai_provider":     settings.AI_PROVIDER,
        "db_backend":      settings.DB_BACKEND,
        "scheduler_mode":  settings.SCHEDULER_MODE,
    }


@app.get("/status", tags=["system"])
async def status():
    from app.ai.pipeline import check_ollama_available
    from app.db.database import get_state
    ollama = await check_ollama_available() if settings.using_local_ai() else {"available": True, "note": "cloud AI"}
    last_run = await get_state("last_run_at")
    return {
        "agent":           "running",
        "version":         settings.AGENT_VERSION,
        "last_run_at":     last_run,
        "ollama":          ollama,
        "deployment_mode": settings.DEPLOYMENT_MODE,
        "ai_provider":     settings.AI_PROVIDER,
        "db_backend":      settings.DB_BACKEND,
        "auto_apply":      settings.AUTO_APPLY_ENABLED,
        "linkedin_apply":  settings.LINKEDIN_APPLY,
    }
