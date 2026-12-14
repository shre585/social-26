import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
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

# CORS Middleware (supports explicit origins, wildcard, and Render *.onrender.com subdomains)
_allow_all_origins = "*" in settings.CORS_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _allow_all_origins else settings.CORS_ORIGINS,
    allow_origin_regex=None if _allow_all_origins else r"^https://.*\.onrender\.com$",
    allow_credentials=not _allow_all_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Range", "Accept-Ranges"],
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
