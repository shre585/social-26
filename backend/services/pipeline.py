import asyncio
import datetime
import traceback
from pathlib import Path
from typing import Dict, Any, List, Optional
from backend.config import settings
from backend.utils.file_utils import (
    load_job,
    save_job,
    get_output_dir
)
from backend.services.ai_providers import get_ai_provider
from backend.services.transcription import (
    probe_media,
    extract_audio,
    transcribe_audio_detailed
)
from backend.services.pdf_processor import extract_pdf_text, extract_docx_text, document_to_segments
from backend.services.text_processor import extract_raw_text, text_to_segments
from backend.services.llm_analysis import analyze_transcript
from backend.services.clip_generator import (
    detect_scenes,
    validate_and_rank,
    generate_clip_srt,
    render_thumbnail,
    render_video_clip_with_details,
    render_audio_clip_and_audiogram
)
from backend.services.speed_processor import validate_speed
from backend.services.platform_formatter import (
    PLATFORM_SPECS,
    compose_post
)
from backend.services.content_generator import (
    build_carousel_slides,
    generate_extras
)

job_semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_JOBS)


def update_job_progress(job_id: str, stage: str, progress: int, message: str, **kwargs):
    """Update job state on disk atomically."""
    job = load_job(job_id)
    if not job:
        return
    job["stage"] = stage
    job["progress"] = progress
    job["message"] = message
    job["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for k, v in kwargs.items():
        job[k] = v
    save_job(job_id, job)


async def build_and_render_clips(
    job_id: str,
    kind: str,
    file_path: Path,
    job_out_dir: Path,
    segments: List[Dict[str, Any]],
    raw_topics: List[Dict[str, Any]],
    total_duration: float,
    scenes: List[float],
    platforms: List[str],
    tone: str,
    min_clip_seconds: int,
    max_clip_seconds: int,
    max_clips: int,
    reframe: str,
    default_speed: float = 1.0,
    platform_speeds: Optional[Dict[str, float]] = None,
    preserve_pitch: bool = True,
) -> tuple[List[Dict[str, Any]], List[str]]:
    """Validate topics, render per-platform media (with speeds), SRTs, thumbnails, and carousels."""
    platform_speeds = platform_speeds or {}
    processing_errors: List[str] = []

    validated_clips = validate_and_rank(
        raw_topics=raw_topics,
        segments=segments,
        total_duration=total_duration,
        scenes=scenes,
        min_clip_seconds=min_clip_seconds,
        max_clip_seconds=max_clip_seconds,
        max_clips=max_clips
    )

    final_clips: List[Dict[str, Any]] = []

    for c in validated_clips:
        cid = c["id"]
        clip_folder = job_out_dir / cid
        clip_folder.mkdir(parents=True, exist_ok=True)

        clip_speed = validate_speed(default_speed)
        srt_path = clip_folder / "captions.srt"
        generate_clip_srt(c["start"], c["end"], segments, srt_path, speed=clip_speed)
        srt_url = f"/files/{job_id}/{cid}/captions.srt"

        thumb_url = None
        if kind == "video":
            thumb_path = clip_folder / "thumbnail.jpg"
            thumb_time = min(total_duration, c["start"] + 1.5) if total_duration > 0 else c["start"]
            if await asyncio.to_thread(render_thumbnail, file_path, thumb_time, thumb_path):
                thumb_url = f"/files/{job_id}/{cid}/thumbnail.jpg"

        slides = build_carousel_slides(
            title=c["title"],
            hook=c["hook"],
            key_points=c["key_points"],
            keywords=c["keywords"]
        )

        audio_clip_url = f"/files/{job_id}/{cid}/clip.mp3" if kind == "audio" else None
        platforms_map: Dict[str, Any] = {}

        for pid in platforms:
            spec = PLATFORM_SPECS.get(pid, PLATFORM_SPECS["instagram"])
            p_speed = validate_speed(platform_speeds.get(pid, clip_speed))

            content_dict = compose_post(
                platform_id=pid,
                title=c["title"],
                caption=c["caption"],
                hashtags=c.get("hashtags", []),
                tone=tone
            )

            media_info = None

            if kind == "video":
                out_vid_name = f"clip_{pid}.mp4"
                out_vid_path = clip_folder / out_vid_name
                render_res = await asyncio.to_thread(
                    render_video_clip_with_details,
                    input_video=file_path,
                    start=c["start"],
                    end=c["end"],
                    platform_id=pid,
                    output_path=out_vid_path,
                    reframe_mode=reframe,
                    speed=p_speed,
                    preserve_pitch=preserve_pitch,
                )
                if render_res.get("success"):
                    media_info = {
                        "url": f"/files/{job_id}/{cid}/{out_vid_name}",
                        "download": f"/api/download/{job_id}/{cid}/{out_vid_name}",
                        "type": "video/mp4",
                        "width": render_res.get("width") or spec["width"],
                        "height": render_res.get("height") or spec["height"],
                        "duration": render_res.get("adjusted_duration", c["duration"] / p_speed),
                        "speed": p_speed,
                        "original_duration": c["duration"],
                        "adjusted_duration": render_res.get("adjusted_duration", c["duration"] / p_speed),
                        "preserve_pitch": preserve_pitch,
                        "speed_processed": abs(p_speed - 1.0) >= 1e-4,
                        "av_sync_diff": render_res.get("av_sync_diff", 0.0),
                        "trimmed": bool(render_res.get("trimmed", False)),
                        "error": None
                    }
                else:
                    err_txt = render_res.get("error") or "FFmpeg render failed"
                    processing_errors.append(f"{cid}/{pid}: {err_txt}")
                    media_info = {
                        "url": "",
                        "download": "",
                        "type": "video/mp4",
                        "width": spec["width"],
                        "height": spec["height"],
                        "duration": c["duration"],
                        "speed": p_speed,
                        "original_duration": c["duration"],
                        "adjusted_duration": round(c["duration"] / p_speed, 3),
                        "preserve_pitch": preserve_pitch,
                        "speed_processed": False,
                        "av_sync_diff": 0.0,
                        "trimmed": False,
                        "error": err_txt
                    }

            elif kind == "audio":
                out_vid_name = f"audiogram_{pid}.mp4"
                out_vid_path = clip_folder / out_vid_name
                mp3_clip_path = clip_folder / "clip.mp3"
                success, err = await asyncio.to_thread(
                    render_audio_clip_and_audiogram,
                    input_audio=file_path,
                    start=c["start"],
                    end=c["end"],
                    platform_id=pid,
                    output_mp3_path=mp3_clip_path,
                    output_video_path=out_vid_path,
                    speed=p_speed,
                    preserve_pitch=preserve_pitch,
                )
                if success:
                    out_meta = await asyncio.to_thread(probe_media, out_vid_path)
                    adj_dur = round(float(out_meta.get("duration") or (c["duration"] / p_speed)), 3)
                    media_info = {
                        "url": f"/files/{job_id}/{cid}/{out_vid_name}",
                        "download": f"/api/download/{job_id}/{cid}/{out_vid_name}",
                        "type": "video/mp4",
                        "width": spec["width"],
                        "height": spec["height"],
                        "duration": adj_dur,
                        "speed": p_speed,
                        "original_duration": c["duration"],
                        "adjusted_duration": adj_dur,
                        "preserve_pitch": preserve_pitch,
                        "speed_processed": abs(p_speed - 1.0) >= 1e-4,
                        "av_sync_diff": round(abs(out_meta.get("video_duration", 0.0) - out_meta.get("audio_duration", 0.0)), 3),
                        "trimmed": False,
                        "error": None
                    }
                else:
                    processing_errors.append(f"{cid}/{pid}: {err}")
                    media_info = {
                        "url": "",
                        "download": "",
                        "type": "video/mp4",
                        "width": spec["width"],
                        "height": spec["height"],
                        "duration": c["duration"],
                        "speed": p_speed,
                        "original_duration": c["duration"],
                        "adjusted_duration": round(c["duration"] / p_speed, 3),
                        "preserve_pitch": preserve_pitch,
                        "speed_processed": False,
                        "av_sync_diff": 0.0,
                        "trimmed": False,
                        "error": err
                    }

            platforms_map[pid] = {
                "label": spec["label"],
                "emoji": spec["emoji"],
                "aspect": spec["aspect"],
                "best_time": spec["best_times"][0] if spec["best_times"] else "Daily",
                "tip": spec["tip"],
                "content": content_dict,
                "media": media_info
            }

        final_clips.append({
            "id": cid,
            "topic": c["topic"],
            "subtopic": c.get("subtopic", ""),
            "title": c["title"],
            "hook": c["hook"],
            "keywords": c["keywords"],
            "hashtags": c.get("hashtags", []),
            "key_points": c["key_points"],
            "importance": c["importance"],
            "confidence": c.get("confidence", 0.85),
            "score": c["score"],
            "reason": c.get("reason", ""),
            "quality_breakdown": c.get("quality_breakdown", {}),
            "start": c["start"],
            "end": c["end"],
            "duration": c["duration"],
            "original_duration": c["original_duration"],
            "adjusted_duration": round(c["original_duration"] / clip_speed, 3),
            "speed": clip_speed,
            "preserve_pitch": preserve_pitch,
            "speed_processed": abs(clip_speed - 1.0) >= 1e-4,
            "carousel": slides,
            "thumbnail": thumb_url,
            "srt": srt_url,
            "audio": audio_clip_url,
            "platforms": platforms_map
        })

    return final_clips, processing_errors


async def run_pipeline(
    job_id: str,
    platforms: List[str],
    purpose: str = "general",
    tone: str = "educational",
    language: str = "english",
    max_clips: int = 5,
    min_clip_seconds: int = 15,
    max_clip_seconds: int = 60,
    reframe: str = "blur",
    default_speed: float = 1.0,
    platform_speeds: Optional[Dict[str, float]] = None,
    preserve_pitch: bool = True,
):
    """Main orchestration pipeline executed in background."""
    async with job_semaphore:
        try:
            job = load_job(job_id)
            if not job:
                return

            pipeline_config = {
                "platforms": platforms,
                "purpose": purpose,
                "tone": tone,
                "language": language,
                "max_clips": max_clips,
                "min_clip_seconds": min_clip_seconds,
                "max_clip_seconds": max_clip_seconds,
                "reframe": reframe,
                "default_speed": default_speed,
                "platform_speeds": platform_speeds or {},
                "preserve_pitch": preserve_pitch,
            }
            update_job_progress(
                job_id,
                "initializing",
                5,
                "Initializing processing pipeline...",
                status="processing",
                error=None,
                pipeline_config=pipeline_config,
            )

            kind = job.get("kind", "video")
            file_path = Path(job.get("filepath", ""))
            job_out_dir = get_output_dir(job_id)
            job_out_dir.mkdir(parents=True, exist_ok=True)

            segments: List[Dict[str, Any]] = []
            detected_lang = language
            total_duration = 0.0
            scenes: List[float] = []
            video_meta: Dict[str, Any] = {}
            speech_detected = True
            stt_warning: Optional[str] = None

            # STEP 1: EXTRACT / READ
            if kind in {"video", "audio"}:
                update_job_progress(job_id, "extract", 15, "Inspecting media and extracting clean audio...")
                video_meta = await asyncio.to_thread(probe_media, file_path)
                total_duration = float(video_meta.get("duration", 0.0))
                wav_path = job_out_dir / "audio_extracted.wav"

                if not video_meta.get("has_audio", False):
                    speech_detected = False
                    stt_warning = "Media contains no audio track. Speech-based topic cutting was skipped."
                else:
                    if not await asyncio.to_thread(extract_audio, file_path, wav_path):
                        wav_path = file_path

                    # STEP 2: TRANSCRIBE
                    update_job_progress(job_id, "transcribe", 30, "Transcribing speech to text with timestamps...")
                    segments, detected_lang, stt_info = await asyncio.to_thread(transcribe_audio_detailed, wav_path)
                    speech_detected = bool(stt_info.get("speech_detected", False))
                    if not speech_detected:
                        stt_warning = stt_info.get("reason") or "No speech detected in this media."

            elif kind == "document":
                update_job_progress(job_id, "extract", 20, "Extracting text structure from document...")
                ext = file_path.suffix.lower()
                doc_text = await asyncio.to_thread(extract_pdf_text if ext == ".pdf" else extract_docx_text, file_path)

                update_job_progress(job_id, "transcribe", 35, "Parsing document concepts and paragraphs...")
                segments = document_to_segments(doc_text)
                total_duration = segments[-1]["end"] if segments else 60.0

            elif kind == "text":
                update_job_progress(job_id, "extract", 20, "Reading plaintext content...")
                doc_text = await asyncio.to_thread(extract_raw_text, file_path)
                update_job_progress(job_id, "transcribe", 35, "Parsing text key sections...")
                segments = text_to_segments(doc_text)
                total_duration = segments[-1]["end"] if segments else 60.0

            # Resolve active AI provider & model info
            active_provider_obj = get_ai_provider()
            ai_provider_name = active_provider_obj.name if active_provider_obj else "mock"
            ai_model_name = None
            if active_provider_obj:
                try:
                    checked = await active_provider_obj.check_model_availability(timeout=8.0)
                    ai_model_name = checked.get("selected_model")
                except Exception:
                    ai_model_name = active_provider_obj.get_selected_model()

            # STEP 3: ANALYZE TRANSCRIPT VIA LLM / HEURISTICS
            raw_topics: List[Dict[str, Any]] = []
            summary = "Media inspected."
            keywords: List[str] = []
            warning: Optional[str] = stt_warning

            if segments:
                update_job_progress(
                    job_id,
                    "analyze",
                    45,
                    f"Analyzing context, topics, and subtopics ({purpose.upper()} mode) using {ai_provider_name.upper()}..."
                )
                analysis, analysis_warning = await analyze_transcript(
                    segments=segments,
                    purpose=purpose,
                    tone=tone,
                    language=language,
                    min_clip_seconds=min_clip_seconds,
                    max_clip_seconds=max_clip_seconds,
                    max_clips=max_clips
                )
                raw_topics = analysis.get("topics", [])
                summary = analysis.get("summary", "Automated content breakdown.")
                keywords = analysis.get("keywords", [])
                if analysis_warning:
                    warning = f"{warning} {analysis_warning}".strip() if warning else analysis_warning
            else:
                summary = stt_warning or "No spoken content detected in this media."

            used_fallback = bool(
                ai_provider_name == "mock"
                or (warning and ("heuristic fallback" in warning.lower() or "ai analysis" in warning.lower() and "failed" in warning.lower()))
            )
            ai_status = "heuristic_fallback" if (used_fallback or not active_provider_obj) else "ai"

            # STEP 4: DETECT SCENES (Video only)
            if kind == "video":
                update_job_progress(job_id, "scenes", 60, "Detecting visual scene boundaries with FFmpeg...")
                scenes = await asyncio.to_thread(detect_scenes, file_path)

            # STEP 5 & 6: VALIDATE, SCORE, AND RENDER CLIPS
            update_job_progress(job_id, "clips", 70, "Validating sentence boundaries & scoring topic clips...")
            final_clips, processing_errors = await build_and_render_clips(
                job_id=job_id,
                kind=kind,
                file_path=file_path,
                job_out_dir=job_out_dir,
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

            # STEP 7: GENERATE EXTRAS
            update_job_progress(job_id, "content", 92, "Generating multi-channel extras & standout learning assets...")
            extras = None
            if segments or final_clips:
                extras = await generate_extras(
                    summary=summary,
                    keywords=keywords,
                    clips=final_clips,
                    total_duration=total_duration,
                    purpose=purpose,
                    tone=tone
                )

            # STEP 8: FINALIZE
            speed_settings = {
                "default_speed": validate_speed(default_speed),
                "platform_speeds": {k: validate_speed(v) for k, v in (platform_speeds or {}).items()},
                "preserve_pitch": preserve_pitch,
            }

            update_job_progress(
                job_id,
                stage="finalize",
                progress=100,
                message="All platform assets ready!" if not warning else "Completed with notices — review warnings below.",
                status="completed",
                warning=warning,
                ai_provider=ai_provider_name,
                ai_model=ai_model_name,
                ai_status=ai_status,
                speech_detected=speech_detected,
                summary=summary,
                keywords=keywords,
                transcript=segments,
                scenes=scenes,
                topics=raw_topics,
                clips=final_clips,
                extras=extras,
                speed_settings=speed_settings,
                processing_errors=processing_errors,
                metadata={
                    "duration": total_duration,
                    "original_duration": total_duration,
                    "width": video_meta.get("width", 1920 if kind == "video" else 0),
                    "height": video_meta.get("height", 1080 if kind == "video" else 0),
                    "has_video": video_meta.get("has_video", kind == "video"),
                    "has_audio": video_meta.get("has_audio", kind in {"video", "audio"}),
                    "language": detected_lang,
                }
            )

        except Exception as e:
            err_msg = str(e)
            traceback.print_exc()
            update_job_progress(
                job_id,
                stage="failed",
                progress=100,
                message=f"Pipeline error: {err_msg}",
                status="failed",
                error=err_msg,
                processing_errors=[err_msg],
            )
