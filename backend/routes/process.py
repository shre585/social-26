import datetime
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, HTTPException
from backend.models.schemas import (
    AnalyzeRetryRequest,
    ProcessRequest,
    RegenerateClipsRequest,
)
from backend.services.ai_providers import get_ai_provider, get_ai_status
from backend.services.content_generator import generate_extras
from backend.services.llm_analysis import analyze_transcript
from backend.services.pipeline import build_and_render_clips, run_pipeline
from backend.utils.file_utils import (
    get_job_dir,
    get_output_dir,
    load_job,
    safe_join,
    save_job,
    validate_job_id_str,
)

router = APIRouter(prefix="/api", tags=["process"])


@router.post("/process")
async def trigger_process(req: ProcessRequest, background_tasks: BackgroundTasks):
    """Trigger the multi-stage AI repurposing pipeline in the background."""
    job_id = validate_job_id_str(req.job_id)
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    if job.get("status") == "processing":
        return {
            "job_id": job_id,
            "status": "processing",
            "message": "Job is already being processed."
        }

    job["status"] = "processing"
    job["stage"] = "queued"
    job["progress"] = 5
    job["message"] = "Processing queued..."
    save_job(job_id, job)

    background_tasks.add_task(
        run_pipeline,
        job_id=job_id,
        platforms=req.platforms,
        purpose=getattr(req, "purpose", "general"),
        tone=req.tone,
        language=req.language,
        max_clips=req.max_clips,
        min_clip_seconds=req.min_clip_seconds,
        max_clip_seconds=req.max_clip_seconds,
        reframe=req.reframe,
        default_speed=req.default_speed,
        platform_speeds=req.platform_speeds,
        preserve_pitch=req.preserve_pitch,
    )

    return {
        "job_id": job_id,
        "status": "processing",
        "message": "Pipeline initiated successfully."
    }


@router.get("/status/{job_id}")
async def get_job_status(job_id: str):
    """Poll pipeline progress, stage, and state."""
    job_id = validate_job_id_str(job_id)
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    return {
        "job_id": job["job_id"],
        "status": job.get("status", "pending"),
        "stage": job.get("stage", "uploaded"),
        "progress": job.get("progress", 0),
        "message": job.get("message", ""),
        "warning": job.get("warning"),
        "error": job.get("error"),
        "ai_provider": job.get("ai_provider"),
        "ai_model": job.get("ai_model"),
        "ai_status": job.get("ai_status"),
    }


@router.get("/ai/status")
async def ai_status(verify: bool = True):
    """Return AI provider availability, active model, and configuration status without exposing keys."""
    return await get_ai_status(verify_live=verify)


@router.post("/clips/regenerate")
async def regenerate_clips(req: RegenerateClipsRequest):
    """Regenerate clips using updated topic filters, duration limits, or platform speeds."""
    job_id = validate_job_id_str(req.job_id)
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    segments = job.get("transcript", [])
    if not segments:
        raise HTTPException(
            status_code=400,
            detail="Cannot regenerate clips because no speech or text segments exist for this job."
        )

    if req.min_clip_seconds >= req.max_clip_seconds:
        raise HTTPException(
            status_code=400,
            detail="min_clip_seconds must be strictly less than max_clip_seconds."
        )

    cfg = job.get("pipeline_config", {})
    platforms = req.platforms or cfg.get("platforms") or ["instagram", "youtube", "x", "linkedin"]
    tone = req.tone or cfg.get("tone") or "educational"
    language = req.language or cfg.get("language") or "english"
    purpose = cfg.get("purpose") or "general"
    reframe = req.reframe or cfg.get("reframe") or "blur"
    default_speed = cfg.get("default_speed", 1.0)
    platform_speeds = req.platform_speeds if req.platform_speeds is not None else cfg.get("platform_speeds", {})
    preserve_pitch = req.preserve_pitch if req.preserve_pitch is not None else cfg.get("preserve_pitch", True)

    job["progress"] = 55
    job["stage"] = "clips"
    job["message"] = "Regenerating clips with updated topic & duration preferences..."
    save_job(job_id, job)

    raw_topics = job.get("topics") or []
    warning = job.get("warning")

    # Re-analyze if no cached topics or if user wants fresh slicing with new duration parameters
    if not raw_topics:
        analysis, analysis_warning = await analyze_transcript(
            segments=segments,
            purpose=purpose,
            tone=tone,
            language=language,
            min_clip_seconds=req.min_clip_seconds,
            max_clip_seconds=req.max_clip_seconds,
            max_clips=req.max_clips,
        )
        raw_topics = analysis.get("topics", [])
        job["topics"] = raw_topics
        if analysis.get("summary"):
            job["summary"] = analysis["summary"]
        if analysis.get("keywords"):
            job["keywords"] = analysis["keywords"]
        warning = analysis_warning

    # Filter topics if topic_filter is specified
    topic_filters = [f.strip().lower() for f in req.topic_filter if f and f.strip()]
    filtered_topics = raw_topics
    if topic_filters:
        filtered_topics = [
            t for t in raw_topics
            if any(
                flt in (
                    f"{t.get('topic', '')} {t.get('subtopic', '')} {t.get('title', '')} {' '.join(t.get('keywords', []))}"
                ).lower()
                for flt in topic_filters
            )
        ]
        if not filtered_topics:
            raise HTTPException(
                status_code=404,
                detail=f"No detected topics matched filter: {', '.join(req.topic_filter)}"
            )

    job_dir = get_job_dir(job_id)
    src_name = Path(job.get("filepath") or job.get("filename") or "").name
    src_path = safe_join(job_dir, src_name) if src_name else Path("")
    out_dir = get_output_dir(job_id)

    total_duration = float(job.get("metadata", {}).get("original_duration") or job.get("metadata", {}).get("duration") or segments[-1]["end"])
    scenes = job.get("scenes", [])

    final_clips, proc_errors = await build_and_render_clips(
        job_id=job_id,
        kind=job.get("kind", "video"),
        file_path=src_path,
        job_out_dir=out_dir,
        segments=segments,
        raw_topics=filtered_topics,
        total_duration=total_duration,
        scenes=scenes,
        platforms=platforms,
        tone=tone,
        min_clip_seconds=req.min_clip_seconds,
        max_clip_seconds=req.max_clip_seconds,
        max_clips=req.max_clips,
        reframe=reframe,
        default_speed=default_speed,
        platform_speeds=platform_speeds,
        preserve_pitch=preserve_pitch,
    )

    extras = await generate_extras(
        summary=job.get("summary") or "",
        keywords=job.get("keywords") or [],
        clips=final_clips,
        total_duration=total_duration,
        purpose=purpose,
        tone=tone,
    )

    job["clips"] = final_clips
    job["extras"] = extras
    job["warning"] = warning
    job["processing_errors"] = proc_errors
    job["pipeline_config"] = {
        **cfg,
        "platforms": platforms,
        "tone": tone,
        "language": language,
        "reframe": reframe,
        "min_clip_seconds": req.min_clip_seconds,
        "max_clip_seconds": req.max_clip_seconds,
        "max_clips": req.max_clips,
        "platform_speeds": platform_speeds,
        "preserve_pitch": preserve_pitch,
    }
    job["stage"] = "finalize"
    job["progress"] = 100
    job["status"] = "completed"
    job["message"] = f"Regenerated {len(final_clips)} clips."
    job["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    save_job(job_id, job)

    return {
        "success": True,
        "job_id": job_id,
        "clips": final_clips,
        "extras": extras,
        "warning": warning,
        "processing_errors": proc_errors,
    }


@router.post("/analyze/retry")
async def retry_ai_analysis(req: AnalyzeRetryRequest):
    """Retry AI topic analysis on an existing job transcript."""
    job_id = validate_job_id_str(req.job_id)
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    segments = job.get("transcript", [])
    if not segments:
        raise HTTPException(
            status_code=400,
            detail="Cannot retry AI analysis: this job has no speech or text transcript."
        )

    provider = get_ai_provider()
    if provider is None:
        raise HTTPException(
            status_code=400,
            detail="No AI API key is configured. Please configure Gemini, OpenAI, or Anthropic in your environment before retrying AI analysis."
        )

    cfg = job.get("pipeline_config", {})
    purpose = req.purpose or cfg.get("purpose") or "general"
    tone = req.tone or cfg.get("tone") or "educational"
    language = req.language or cfg.get("language") or "english"
    min_clip_seconds = req.min_clip_seconds or cfg.get("min_clip_seconds") or 15
    max_clip_seconds = req.max_clip_seconds or cfg.get("max_clip_seconds") or 60
    max_clips = req.max_clips or cfg.get("max_clips") or 5
    platforms = cfg.get("platforms") or ["instagram", "youtube", "x", "linkedin"]
    reframe = cfg.get("reframe") or "blur"
    default_speed = cfg.get("default_speed", 1.0)
    platform_speeds = cfg.get("platform_speeds", {})
    preserve_pitch = cfg.get("preserve_pitch", True)

    checked = await provider.check_model_availability(timeout=8.0)
    model_name = checked.get("selected_model") or provider.get_selected_model()

    analysis, warning = await analyze_transcript(
        segments=segments,
        purpose=purpose,
        tone=tone,
        language=language,
        min_clip_seconds=min_clip_seconds,
        max_clip_seconds=max_clip_seconds,
        max_clips=max_clips,
    )

    used_fallback = bool(warning and ("failed" in warning.lower() or "not configured" in warning.lower()))
    ai_status_str = "heuristic_fallback" if used_fallback else "ai"

    raw_topics = analysis.get("topics", [])
    job_dir = get_job_dir(job_id)
    src_name = Path(job.get("filepath") or job.get("filename") or "").name
    src_path = safe_join(job_dir, src_name) if src_name else Path("")
    out_dir = get_output_dir(job_id)
    total_duration = float(job.get("metadata", {}).get("original_duration") or job.get("metadata", {}).get("duration") or segments[-1]["end"])
    scenes = job.get("scenes", [])

    final_clips, proc_errors = await build_and_render_clips(
        job_id=job_id,
        kind=job.get("kind", "video"),
        file_path=src_path,
        job_out_dir=out_dir,
        segments=segments,
        raw_topics=raw_topics,
        total_duration=total_duration,
        scenes=scenes,
        platforms=platforms,
        tone=tone,
        min_clip_seconds=min_clip_seconds,
        max_clip_seconds=max_clip_seconds,
        max_clips=max_clips,
        reframe=reframe,
        default_speed=default_speed,
        platform_speeds=platform_speeds,
        preserve_pitch=preserve_pitch,
    )

    extras = await generate_extras(
        summary=analysis.get("summary") or "",
        keywords=analysis.get("keywords") or [],
        clips=final_clips,
        total_duration=total_duration,
        purpose=purpose,
        tone=tone,
    )

    job["ai_provider"] = provider.name
    job["ai_model"] = model_name
    job["ai_status"] = ai_status_str
    job["summary"] = analysis.get("summary")
    job["keywords"] = analysis.get("keywords", [])
    job["topics"] = raw_topics
    job["clips"] = final_clips
    job["extras"] = extras
    job["warning"] = warning
    job["processing_errors"] = proc_errors
    job["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    save_job(job_id, job)

    return {
        "success": not used_fallback,
        "job_id": job_id,
        "ai_provider": provider.name,
        "ai_model": model_name,
        "ai_status": ai_status_str,
        "warning": warning,
        "summary": job["summary"],
        "keywords": job["keywords"],
        "clips": final_clips,
        "extras": extras,
    }
