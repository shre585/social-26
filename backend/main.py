import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from backend.config import settings
from backend.routes import upload, process, results, speed
from backend.routes.settings import router as settings_router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("repurposer")

app = FastAPI(
    title="Social Media Repurposer API",
    description="Turn any lecture, video, audio, or document into platform-ready viral content.",
    version="1.0.0"
)

# CORS Middleware (explicit configured origins only; never wildcard in production)
_allow_all_origins = "*" in settings.CORS_ORIGINS and settings.ENVIRONMENT != "production"
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _allow_all_origins else settings.CORS_ORIGINS,
    allow_credentials=not _allow_all_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Range", "If-Range"],
    expose_headers=["Content-Disposition", "Content-Range", "Accept-Ranges"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Ensure unhandled 500 errors return sanitized JSON with CORS headers for allowed origins."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    headers = {}
    origin = (request.headers.get("origin") or "").rstrip("/")
    if origin and (_allow_all_origins or origin in settings.CORS_ORIGINS):
        headers["Access-Control-Allow-Origin"] = "*" if _allow_all_origins else origin
        headers["Vary"] = "Origin"
        if not _allow_all_origins:
            headers["Access-Control-Allow-Credentials"] = "true"
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Please retry or check server logs."},
        headers=headers,
    )

# Static files mount for generated video/audio/subtitles (supports HTTP 206 Range seeking)
settings.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/files", StaticFiles(directory=str(settings.OUTPUT_DIR)), name="files")

# Include Routers
app.include_router(upload.router)
app.include_router(process.router)
app.include_router(results.router)
app.include_router(speed.router)
app.include_router(settings_router)

@app.get("/")
async def root():
    return {
        "app": "Social Media Repurposer",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/health"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
