import asyncio
import datetime
from pathlib import Path
from typing import Any, Dict, List
from fastapi import APIRouter, HTTPException
from backend.models.schemas import SpeedPreviewRequest, SpeedApplyRequest
from backend.services.clip_generator import (
    generate_clip_srt,
    render_audio_clip_and_audiogram,
)
from backend.services.platform_formatter import PLATFORM_SPECS
from backend.services.speed_processor import (
    apply_speed_to_media,
    calculate_speed_preview,
    validate_speed,
)
from backend.services.transcription import probe_media
from backend.utils.file_utils import (
    get_job_dir,
    get_output_dir,
    load_job,
    safe_join,
    save_job,
    validate_job_id_str,
)

router = APIRouter(prefix="/api/speed", tags=["speed"])


def _resolve_source_media(job_id: str, job: Dict[str, Any]) -> Path:
    """Safely resolve the original uploaded media path inside UPLOAD_DIR/job_id."""
    job_dir = get_job_dir(job_id)
    filename = Path(job.get("filepath") or job.get("filename") or "").name
    if not filename:
        raise HTTPException(status_code=400, detail="Job has no valid source filename.")
    safe_src = safe_join(job_dir, filename)
    if not safe_src or not safe_src.is_file():
        raise HTTPException(status_code=404, detail="Original source media file not found on disk.")
    return safe_src


@router.post("/preview")
async def preview_speed(req: SpeedPreviewRequest):
    """Calculate expected adjusted duration and speed settings without modifying files."""
    job_id = validate_job_id_str(req.job_id)
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    try:
        spd = validate_speed(req.speed)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    clip_id = (req.clip_id or "original").strip()
    orig_duration = 0.0

    if clip_id == "original":
        meta_dur = float(job.get("metadata", {}).get("original_duration") or job.get("metadata", {}).get("duration") or 0.0)
        if meta_dur <= 0:
            src_path = _resolve_source_media(job_id, job)
            meta_dur = float(probe_media(src_path).get("duration") or 0.0)
        orig_duration = meta_dur
    else:
        clips = job.get("clips", [])
        target_clip = next((c for c in clips if c.get("id") == clip_id), None)
        if not target_clip:
            raise HTTPException(status_code=404, detail=f"Clip '{clip_id}' not found.")
        orig_duration = float(target_clip.get("original_duration") or target_clip.get("duration") or 0.0)

    preview = calculate_speed_preview(
        original_duration=orig_duration,
        speed=spd,
        platform_id=req.platform,
        preserve_pitch=req.preserve_pitch,
    )
    return {
        "job_id": job_id,
        "clip_id": clip_id,
        "platform": req.platform,
        **preview,
    }


@router.post("/apply")
async def apply_speed(req: SpeedApplyRequest):
    """
    Apply playback speed via FFmpeg to:
    - 'original': the uploaded original video/audio
    - '<clip_id>' + platform: a specific platform-formatted clip
    - '<clip_id>' (no platform or 'all'): all platform outputs of a clip
    - 'all_clips': all generated clips in the job
    """
    job_id = validate_job_id_str(req.job_id)
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    kind = job.get("kind", "video")
    if kind not in {"video", "audio"}:
        raise HTTPException(status_code=400, detail=f"Speed control is only supported for video and audio jobs (got '{kind}').")

    try:
        spd = validate_speed(req.speed)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    src_path = _resolve_source_media(job_id, job)
    out_dir = get_output_dir(job_id)
    clip_id = (req.clip_id or "original").strip()
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

    # Case 1: Apply speed to original uploaded video/audio
    if clip_id == "original":
        ext = ".mp3" if kind == "audio" else ".mp4"
        speed_tag = f"{spd:.2f}".replace(".", "_")
        out_name = f"original_speed_{speed_tag}x{ext}"
        out_path = safe_join(out_dir, out_name)
        if not out_path:
            raise HTTPException(status_code=400, detail="Invalid output file path.")

        res = await asyncio.to_thread(
            apply_speed_to_media,
            input_path=src_path,
            output_path=out_path,
            speed=spd,
            preserve_pitch=req.preserve_pitch,
        )
        if not res.get("success"):
            err_msg = res.get("error") or "FFmpeg failed to apply speed."
            job.setdefault("processing_errors", []).append(f"original@{spd}x: {err_msg}")
            save_job(job_id, job)
            raise HTTPException(status_code=500, detail=err_msg)

        output_entry = {
            "url": f"/files/{job_id}/{out_name}",
            "download": f"/api/download/{job_id}/{out_name}",
            "speed": res["speed"],
            "mode": res["mode"],
            "original_duration": res["original_duration"],
            "adjusted_duration": res["adjusted_duration"],
            "preserve_pitch": req.preserve_pitch,
            "speed_processed": res["speed_processed"],
            "av_sync_diff": res.get("av_sync_diff", 0.0),
            "updated_at": now_iso,
        }
        job.setdefault("original_speed_outputs", {})[f"{spd:.2f}"] = output_entry
        job.setdefault("speed_settings", {})["original"] = {
            "speed": res["speed"],
            "preserve_pitch": req.preserve_pitch,
            "adjusted_duration": res["adjusted_duration"],
            "original_duration": res["original_duration"],
            "speed_processed": res["speed_processed"],
            "url": output_entry["url"],
            "download": output_entry["download"],
        }
        job["updated_at"] = now_iso
        save_job(job_id, job)

        return {
            "success": True,
            "job_id": job_id,
            "clip_id": "original",
            **output_entry,
        }

    # Case 2: Apply speed to one clip or all clips
    clips: List[Dict[str, Any]] = job.get("clips", [])
    if not clips:
        raise HTTPException(status_code=404, detail="No generated clips found for this job.")

    if clip_id == "all_clips":
        target_clips = clips
    else:
        match = next((c for c in clips if c.get("id") == clip_id), None)
        if not match:
            raise HTTPException(status_code=404, detail=f"Clip '{clip_id}' not found.")
        target_clips = [match]

    req_platform = req.platform.strip() if req.platform and req.platform.strip() not in {"", "all"} else None
    if req_platform and req_platform not in PLATFORM_SPECS:
        raise HTTPException(status_code=400, detail=f"Unsupported platform '{req_platform}'.")

    reframe_mode = job.get("pipeline_config", {}).get("reframe", "blur")
    segments = job.get("transcript", [])
    updated_results: List[Dict[str, Any]] = []

    for clip in target_clips:
        cid = clip["id"]
        clip_folder = safe_join(out_dir, cid)
        if not clip_folder:
            raise HTTPException(status_code=400, detail="Invalid clip directory path.")
        clip_folder.mkdir(parents=True, exist_ok=True)

        c_start = float(clip["start"])
        c_end = float(clip["end"])
        orig_clip_dur = float(clip.get("original_duration") or (c_end - c_start))
        platforms_map = clip.get("platforms", {})

        target_pids = [req_platform] if req_platform else list(platforms_map.keys())
        if req_platform and req_platform not in platforms_map:
            raise HTTPException(status_code=404, detail=f"Platform '{req_platform}' not found on clip '{cid}'.")

        for pid in target_pids:
            spec = PLATFORM_SPECS.get(pid, PLATFORM_SPECS["instagram"])
            if kind == "video":
                out_vid_name = f"clip_{pid}.mp4"
                out_vid_path = safe_join(clip_folder, out_vid_name)
                if not out_vid_path:
                    raise HTTPException(status_code=400, detail="Invalid output file path.")

                res = await asyncio.to_thread(
                    apply_speed_to_media,
                    input_path=src_path,
                    output_path=out_vid_path,
                    speed=spd,
                    preserve_pitch=req.preserve_pitch,
                    start=c_start,
                    end=c_end,
                    platform_id=pid,
                    reframe_mode=reframe_mode,
                )
                if not res.get("success"):
                    err_msg = res.get("error") or f"FFmpeg failed on {cid}/{pid}"
                    job.setdefault("processing_errors", []).append(f"{cid}/{pid}@{spd}x: {err_msg}")
                    save_job(job_id, job)
                    raise HTTPException(status_code=500, detail=err_msg)

                platforms_map[pid]["media"] = {
                    "url": f"/files/{job_id}/{cid}/{out_vid_name}?v={int(datetime.datetime.now().timestamp())}",
                    "download": f"/api/download/{job_id}/{cid}/{out_vid_name}",
                    "type": "video/mp4",
                    "width": res.get("width") or spec["width"],
                    "height": res.get("height") or spec["height"],
                    "duration": res["adjusted_duration"],
                    "speed": res["speed"],
                    "original_duration": orig_clip_dur,
                    "adjusted_duration": res["adjusted_duration"],
                    "preserve_pitch": req.preserve_pitch,
                    "speed_processed": res["speed_processed"],
                    "av_sync_diff": res.get("av_sync_diff", 0.0),
                    "trimmed": bool(res.get("trimmed", False)),
                    "error": None,
                }
            elif kind == "audio":
                out_vid_name = f"audiogram_{pid}.mp4"
                out_vid_path = safe_join(clip_folder, out_vid_name)
                mp3_path = safe_join(clip_folder, "clip.mp3")
                if not out_vid_path or not mp3_path:
                    raise HTTPException(status_code=400, detail="Invalid output file path.")
                ok, err = await asyncio.to_thread(
                    render_audio_clip_and_audiogram,
                    input_audio=src_path,
                    start=c_start,
                    end=c_end,
                    platform_id=pid,
                    output_mp3_path=mp3_path,
                    output_video_path=out_vid_path,
                    speed=spd,
                    preserve_pitch=req.preserve_pitch,
                )
                if not ok:
                    job.setdefault("processing_errors", []).append(f"{cid}/{pid}@{spd}x: {err}")
                    save_job(job_id, job)
                    raise HTTPException(status_code=500, detail=err or "Audio speed render failed.")

                out_meta = await asyncio.to_thread(probe_media, out_vid_path)
                adj_dur = round(float(out_meta.get("duration") or (orig_clip_dur / spd)), 3)
                platforms_map[pid]["media"] = {
                    "url": f"/files/{job_id}/{cid}/{out_vid_name}?v={int(datetime.datetime.now().timestamp())}",
                    "download": f"/api/download/{job_id}/{cid}/{out_vid_name}",
                    "type": "video/mp4",
                    "width": spec["width"],
                    "height": spec["height"],
                    "duration": adj_dur,
                    "speed": spd,
                    "original_duration": orig_clip_dur,
                    "adjusted_duration": adj_dur,
                    "preserve_pitch": req.preserve_pitch,
                    "speed_processed": abs(spd - 1.0) >= 1e-4,
                    "av_sync_diff": round(abs(out_meta.get("video_duration", 0.0) - out_meta.get("audio_duration", 0.0)), 3),
                    "trimmed": False,
                    "error": None,
                }

        # Update clip-level speed metadata & SRT when applying to all platforms of the clip
        if req_platform is None:
            if segments:
                srt_path = safe_join(clip_folder, "captions.srt")
                if srt_path:
                    generate_clip_srt(c_start, c_end, segments, srt_path, speed=spd)
            first_media = next((p.get("media") for p in platforms_map.values() if p.get("media")), None)
            adj_clip_dur = first_media["adjusted_duration"] if first_media else round(orig_clip_dur / spd, 3)
            clip["speed"] = spd
            clip["original_duration"] = orig_clip_dur
            clip["adjusted_duration"] = adj_clip_dur
            clip["duration"] = adj_clip_dur
            clip["preserve_pitch"] = req.preserve_pitch
            clip["speed_processed"] = abs(spd - 1.0) >= 1e-4

        updated_results.append(clip)

    job.setdefault("speed_settings", {}).setdefault("clips", {})[clip_id] = {
        "platform": req_platform or "all",
        "speed": spd,
        "preserve_pitch": req.preserve_pitch,
        "updated_at": now_iso,
    }
    job["updated_at"] = now_iso
    save_job(job_id, job)

    target_media = None
    if len(updated_results) == 1 and req_platform:
        target_media = updated_results[0].get("platforms", {}).get(req_platform, {}).get("media")

    return {
        "success": True,
        "job_id": job_id,
        "clip_id": clip_id,
        "platform": req_platform or "all",
        "speed": spd,
        "preserve_pitch": req.preserve_pitch,
        "speed_processed": abs(spd - 1.0) >= 1e-4,
        "original_duration": target_media["original_duration"] if target_media else updated_results[0]["original_duration"],
        "adjusted_duration": target_media["adjusted_duration"] if target_media else updated_results[0]["adjusted_duration"],
        "media": target_media,
        "clips": updated_results,
    }
