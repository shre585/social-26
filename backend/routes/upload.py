import asyncio
import datetime
import ipaddress
import os
import shutil
import socket
from pathlib import Path
from urllib.parse import urlparse
from fastapi import APIRouter, UploadFile, File, HTTPException
from backend.config import settings
from backend.models.schemas import UploadResponse, UploadUrlRequest
from backend.services.transcription import probe_media
from backend.utils.file_utils import (
    generate_job_id,
    get_job_dir,
    save_job,
    get_kind_from_filename
)

router = APIRouter(prefix="/api", tags=["upload"])

@router.post("/upload", response_model=UploadResponse)
async def upload_file(file: UploadFile = File(...)):
    """Stream uploaded file directly to disk with size and extension validation."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded file has no filename.")

    kind = get_kind_from_filename(file.filename)
    job_id = generate_job_id()
    job_dir = get_job_dir(job_id)

    # Sanitize filename
    safe_name = Path(file.filename).name.replace(" ", "_")
    target_path = job_dir / safe_name

    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    total_bytes = 0

    try:
        with open(target_path, "wb") as out_f:
            while True:
                chunk = await file.read(1024 * 1024)  # 1MB chunk
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    out_f.close()
                    shutil.rmtree(job_dir, ignore_errors=True)
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum upload limit of {settings.MAX_UPLOAD_MB}MB."
                    )
                await asyncio.to_thread(out_f.write, chunk)
    except HTTPException:
        raise
    except Exception as e:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Failed to stream upload to disk: {str(e)}")
    finally:
        await file.close()

    size_mb = round(total_bytes / (1024 * 1024), 2)
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    media_meta = (await asyncio.to_thread(probe_media, target_path)) if kind in {"video", "audio"} else {}

    job_data = {
        "job_id": job_id,
        "kind": kind,
        "filename": safe_name,
        "filepath": str(target_path),
        "source_url": None,
        "status": "pending",
        "stage": "uploaded",
        "progress": 0,
        "message": "File uploaded successfully. Choose settings and click Repurpose.",
        "error": None,
        "warning": None,
        "ai_provider": settings.active_llm_provider,
        "ai_model": None,
        "ai_status": "pending",
        "speech_detected": True,
        "created_at": now_iso,
        "updated_at": now_iso,
        "metadata": {
            "size_mb": size_mb,
            "duration": media_meta.get("duration", 0.0),
            "original_duration": media_meta.get("duration", 0.0),
            "width": media_meta.get("width", 0),
            "height": media_meta.get("height", 0),
            "has_video": media_meta.get("has_video", kind == "video"),
            "has_audio": media_meta.get("has_audio", kind in {"video", "audio"}),
        },
        "pipeline_config": {},
        "transcript": [],
        "scenes": [],
        "topics": [],
        "summary": None,
        "keywords": [],
        "clips": [],
        "extras": None,
        "speed_settings": {},
        "original_speed_outputs": {},
        "processing_errors": []
    }
    save_job(job_id, job_data)

    return UploadResponse(
        job_id=job_id,
        filename=safe_name,
        kind=kind,
        size_mb=size_mb,
        duration=media_meta.get("duration", 0.0) if media_meta else None,
        message="Upload complete"
    )

def _validate_public_url(url: str) -> str:
    """Block SSRF attempts targeting localhost, metadata endpoints, or private IP ranges."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(status_code=400, detail="Invalid URL. Must be a public http:// or https:// URL.")

    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1", "metadata.google.internal"}:
        raise HTTPException(status_code=400, detail="Private or local URLs are not permitted.")

    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            raise HTTPException(status_code=400, detail="Private or internal IP URLs are not permitted.")
    except ValueError:
        try:
            resolved = socket.getaddrinfo(host, None)
            for _, _, _, _, sockaddr in resolved:
                ip_val = ipaddress.ip_address(sockaddr[0])
                if ip_val.is_private or ip_val.is_loopback or ip_val.is_link_local:
                    raise HTTPException(status_code=400, detail="URL resolves to a restricted private IP address.")
        except HTTPException:
            raise
        except Exception:
            pass
    return url


@router.post("/upload-url", response_model=UploadResponse)
async def upload_from_url(req: UploadUrlRequest):
    """Download video or audio from YouTube or public URL via yt-dlp."""
    url = _validate_public_url(req.url.strip())

    job_id = generate_job_id()
    job_dir = get_job_dir(job_id)

    try:
        import yt_dlp
    except ImportError:
        raise HTTPException(
            status_code=501,
            detail="yt-dlp is not installed. Please install it or upload files directly."
        )

    out_template = str(job_dir / "%(title).50s.%(ext)s")

    ydl_opts = {
        "format": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": settings.MAX_UPLOAD_MB * 1024 * 1024
    }

    def _download_yt() -> Path:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            downloaded_filename = ydl.prepare_filename(info)
            p = Path(downloaded_filename)
            if not p.exists():
                matching = list(job_dir.glob("*.*"))
                if matching:
                    p = matching[0]
            return p

    try:
        target_path = await asyncio.to_thread(_download_yt)

    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to download video from URL: {str(e)}")

    if not target_path.exists():
        raise HTTPException(status_code=500, detail="Downloaded media file not found on disk.")

    size_mb = round(target_path.stat().st_size / (1024 * 1024), 2)
    kind = get_kind_from_filename(target_path.name)
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    media_meta = (await asyncio.to_thread(probe_media, target_path)) if kind in {"video", "audio"} else {}

    job_data = {
        "job_id": job_id,
        "kind": kind,
        "filename": target_path.name,
        "filepath": str(target_path),
        "source_url": url,
        "status": "pending",
        "stage": "uploaded",
        "progress": 0,
        "message": "URL media imported successfully.",
        "error": None,
        "warning": None,
        "ai_provider": settings.active_llm_provider,
        "ai_model": None,
        "ai_status": "pending",
        "speech_detected": True,
        "created_at": now_iso,
        "updated_at": now_iso,
        "metadata": {
            "size_mb": size_mb,
            "source_url": url,
            "duration": media_meta.get("duration", 0.0),
            "original_duration": media_meta.get("duration", 0.0),
            "width": media_meta.get("width", 0),
            "height": media_meta.get("height", 0),
            "has_video": media_meta.get("has_video", kind == "video"),
            "has_audio": media_meta.get("has_audio", kind in {"video", "audio"}),
        },
        "pipeline_config": {},
        "transcript": [],
        "scenes": [],
        "topics": [],
        "summary": None,
        "keywords": [],
        "clips": [],
        "extras": None,
        "speed_settings": {},
        "original_speed_outputs": {},
        "processing_errors": []
    }
    save_job(job_id, job_data)

    return UploadResponse(
        job_id=job_id,
        filename=target_path.name,
        kind=kind,
        size_mb=size_mb,
        duration=media_meta.get("duration", 0.0) if media_meta else None,
        message="URL downloaded successfully"
    )
