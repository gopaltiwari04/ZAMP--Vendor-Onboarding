from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.responses import JSONResponse

from app.api.demo_presets import ensure_generated_fixtures
from app.api.integration_routes import router as integration_router
from app.api.portal_routes import router as portal_router
from app.api.review_routes import router as review_router
from app.api.routes import router as api_router
from app.auth.routes import router as auth_router
from app.config import settings
from app.database import SessionLocal, init_db
from app.logging_config import logger
from app.rate_limit import limiter
from app.seed import seed_reference_data
from app.services.pipeline import recover_stale_runs


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_reference_data(db)
        recover_stale_runs(db)
    finally:
        db.close()
    ensure_generated_fixtures(max_age_hours=24)
    app.state.db_factory = SessionLocal
    app.state.background_tasks = set()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Production B2B Vendor Onboarding SaaS platform with dual portals, RBAC, multimodal Gemini extraction, deterministic Gates G1-G6, transactional emails, and webhooks.",
        lifespan=lifespan,
    )

    app.state.limiter = limiter

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
        return JSONResponse(
            status_code=429,
            content={"detail": f"Rate limit exceeded: {exc.detail}"},
        )

    @app.middleware("http")
    async def add_security_headers_and_error_json(request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.exception(
                "Unhandled server exception",
                extra={"extra_data": {"method": request.method, "path": request.url.path}},
            )
            response = JSONResponse(
                status_code=500,
                content={"detail": f"Internal server error ({type(exc).__name__})."},
            )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router)
    app.include_router(api_router)
    app.include_router(portal_router)
    app.include_router(review_router)
    app.include_router(integration_router)
    return app


app = create_app()
