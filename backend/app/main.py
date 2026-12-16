import os
import re
import threading
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Final

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.assessments import router as assessments_router
from app.api.auth import router as auth_router
from app.api.reports import router as reports_router
from app.api.simulator import router as simulator_router
from app.api.submissions import router as submissions_router
from app.models.database import init_db

FRONTEND_DIST: Final[Path] = Path(__file__).resolve().parents[2] / "frontend" / "dist"
DEFAULT_ALLOWED_ORIGINS: Final[list[str]] = [
    "https://concepttrace.onrender.com",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
CONTENT_SECURITY_POLICY: Final[str] = (
    "default-src 'self'; "
    "script-src 'self' https://accounts.google.com; "
    "style-src 'self' 'unsafe-inline' https://accounts.google.com; "
    "img-src 'self' data: https://*.googleusercontent.com; "
    "connect-src 'self' http://localhost:8000 https://accounts.google.com; "
    "frame-src https://accounts.google.com; "
    "frame-ancestors 'none';"
)
_WRITE_ANSWER_PATH_RE: Final[re.Pattern[str]] = re.compile(
    r"^/api/assessments/[^/]+/answer$"
)


def _get_allowed_origins() -> list[str]:
    raw = os.environ.get("ALLOWED_ORIGINS", "").strip()
    if not raw:
        return list(DEFAULT_ALLOWED_ORIGINS)
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or list(DEFAULT_ALLOWED_ORIGINS)


class SlidingWindowRateLimiter:
    """Lightweight thread-safe sliding-window rate limiter keyed by client IP."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, client_ip: str, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        with self._lock:
            bucket = self._hits[client_ip]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False
            bucket.append(current)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)


def _is_rate_limited_write(method: str, path: str) -> bool:
    if method != "POST":
        return False
    return path == "/api/submissions" or bool(_WRITE_ANSWER_PATH_RE.match(path))


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


app = FastAPI(
    title="ConceptTrace API",
    version="0.5.0",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.middleware("http")
async def security_and_rate_limit_middleware(
    request: Request,
    call_next: Callable[[Request], Response],
) -> Response:
    if (
        not os.environ.get("PYTEST_CURRENT_TEST")
        and _is_rate_limited_write(request.method, request.url.path)
    ):
        client_ip = request.client.host if request.client else "unknown"
        if not rate_limiter.allow(client_ip):
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please try again shortly."},
                headers={"Retry-After": "60"},
            )

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(auth_router, prefix="/api")
app.include_router(submissions_router, prefix="/api")
app.include_router(assessments_router, prefix="/api")
app.include_router(reports_router, prefix="/api")
app.include_router(simulator_router, prefix="/api")

if FRONTEND_DIST.exists():
    dist_root = FRONTEND_DIST.resolve()
    assets_dir = dist_root / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if ".." in full_path.replace("\\", "/").split("/"):
            raise HTTPException(status_code=404, detail="Not found")

        target_path = (dist_root / full_path).resolve()
        if not target_path.is_relative_to(dist_root):
            raise HTTPException(status_code=404, detail="Not found")

        if full_path and target_path.is_file():
            return FileResponse(target_path)

        suffix = Path(full_path).suffix.lower()
        if suffix and suffix != ".html":
            raise HTTPException(status_code=404, detail="Not found")

        index_path = (dist_root / "index.html").resolve()
        if not index_path.is_relative_to(dist_root) or not index_path.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(index_path)
