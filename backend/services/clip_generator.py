import re
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
from backend.config import settings
from backend.utils.file_utils import (
    run_subprocess,
    seconds_to_srt_time,
)
from backend.services.platform_formatter import PLATFORM_SPECS
from backend.services.llm_analysis import build_sentence_units
from backend.services.speed_processor import (
    apply_speed_to_media,
    build_atempo_filters,
    validate_speed,
)
from backend.services.transcription import probe_media


def detect_scenes(video_path: Path) -> List[float]:
    """
    Detect video scene cuts using FFmpeg scene filter.
    Returns sorted list of scene change timestamps in seconds, deduplicated within 1s.
    """
    meta = probe_media(video_path)
    if not meta.get("has_video", True):
        return []

    cmd = [
        settings.FFMPEG_BIN,
        "-threads", str(settings.FFMPEG_THREADS),
        "-i", str(video_path),
        "-vf", "fps=2,scale=320:-2,select='gt(scene,0.35)',showinfo",
        "-f", "null",
        "-"
    ]
    code, stdout, stderr = run_subprocess(cmd, timeout=120)

    raw_timestamps = []
    matches = re.findall(r"pts_time:([0-9\.]+)", stderr)
    for m in matches:
        try:
            raw_timestamps.append(float(m))
        except ValueError:
            pass

    deduped = []
    for ts in sorted(raw_timestamps):
        if not deduped or (ts - deduped[-1]) >= 1.0:
            deduped.append(round(ts, 2))

    return deduped


def clamp(val: float, min_val: float = 0.0, max_val: float = 1.0) -> float:
    return max(min_val, min(max_val, val))


def _split_long_topic(
    topic_dict: Dict[str, Any],
    units: List[Dict[str, Any]],
    start: float,
    end: float,
    min_clip_seconds: int,
    max_clip_seconds: int,
) -> List[Dict[str, Any]]:
    """
    If a topic exceeds max_clip_seconds, split it into logical subtopic slices
    aligned strictly to sentence boundaries.
    """
    in_range = [u for u in units if u["end"] > start and u["start"] < end]
    if not in_range or (end - start) <= max_clip_seconds:
        return [{**topic_dict, "start": start, "end": end}]

    slices: List[Dict[str, Any]] = []
    current_group: List[Dict[str, Any]] = []

    for u in in_range:
        if not current_group:
            current_group.append(u)
            continue
        projected_dur = u["end"] - current_group[0]["start"]
        if projected_dur <= max_clip_seconds:
            current_group.append(u)
        else:
            slices.append(current_group)
            current_group = [u]

    if current_group:
        # Merge tiny trailing fragment into previous slice if within reasonable tolerance, or keep if >= 5s
        if slices and (current_group[-1]["end"] - current_group[0]["start"]) < min(5.0, float(min_clip_seconds)):
            pass
        else:
            slices.append(current_group)

    out: List[Dict[str, Any]] = []
    base_subtopic = topic_dict.get("subtopic") or topic_dict.get("topic") or "Part"
    for idx, grp in enumerate(slices, 1):
        s_start = grp[0]["start"]
        s_end = grp[-1]["end"]
        if (s_end - s_start) < 3.0:
            continue
        part_label = f"{base_subtopic} (Part {idx})" if len(slices) > 1 else base_subtopic
        title_base = topic_dict.get("title", "Highlight")
        part_title = f"{title_base} ({idx}/{len(slices)})" if len(slices) > 1 else title_base
        out.append({
            **topic_dict,
            "subtopic": part_label,
            "title": part_title[:65],
            "start": round(s_start, 2),
            "end": round(s_end, 2),
        })
    return out if out else [{**topic_dict, "start": start, "end": min(end, round(start + max_clip_seconds, 2))}]


def validate_and_rank(
    raw_topics: List[Dict[str, Any]],
    segments: List[Dict[str, Any]],
    total_duration: float,
    scenes: List[float],
    min_clip_seconds: int = 15,
    max_clip_seconds: int = 60,
    max_clips: int = 5
) -> List[Dict[str, Any]]:
    """
    Validate suggested timestamps against sentence-aligned transcript boundaries,
    split overly long topics into subtopics, compute 8-factor topic quality score,
    remove overlapping/duplicate clips, and rank the best clips.
    """
    if not segments or not raw_topics:
        return []

    if total_duration <= 0:
        total_duration = float(segments[-1]["end"]) if segments else 60.0

    units = build_sentence_units(segments)
    unit_starts = [u["start"] for u in units]
    unit_ends = [u["end"] for u in units]
    seg_starts = [float(s["start"]) for s in segments]
    seg_ends = [float(s["end"]) for s in segments]

    all_starts = sorted(set(unit_starts + seg_starts))
    all_ends = sorted(set(unit_ends + seg_ends))

    expanded_topics: List[Dict[str, Any]] = []
    for t in raw_topics:
        raw_start = clamp(float(t.get("start", 0.0)), 0.0, total_duration)
        raw_end = clamp(float(t.get("end", raw_start + 30.0)), 0.0, total_duration)
        if raw_end <= raw_start:
            continue

        # Snap start preferring complete sentence starts within 8s
        start_candidates = [b for b in unit_starts if abs(b - raw_start) <= 8.0]
        if not start_candidates:
            start_candidates = [b for b in all_starts if abs(b - raw_start) <= 8.0]
        snapped_start = min(start_candidates, key=lambda b: abs(b - raw_start)) if start_candidates else raw_start
        start_aligned = snapped_start in unit_starts

        # Snap end preferring complete sentence ends within 8s
        end_candidates = [b for b in unit_ends if abs(b - raw_end) <= 8.0 and b > snapped_start]
        if not end_candidates:
            end_candidates = [b for b in all_ends if abs(b - raw_end) <= 8.0 and b > snapped_start]
        snapped_end = min(end_candidates, key=lambda b: abs(b - raw_end)) if end_candidates else raw_end
        end_aligned = snapped_end in unit_ends

        if snapped_end <= snapped_start:
            continue

        # Split overly long topics at sentence boundaries before enforcing bounds
        split_parts = _split_long_topic(
            t, units, snapped_start, snapped_end, min_clip_seconds, max_clip_seconds
        )
        for part in split_parts:
            part["_start_aligned"] = start_aligned or (part["start"] in unit_starts)
            part["_end_aligned"] = end_aligned or (part["end"] in unit_ends)
            expanded_topics.append(part)

    candidates: List[Dict[str, Any]] = []

    for t in expanded_topics:
        start = float(t["start"])
        end = float(t["end"])
        cur_dur = end - start

        # Extend short clips to min_clip_seconds at sentence end if possible
        if cur_dur < min_clip_seconds and (start + min_clip_seconds) <= total_duration:
            valid_ends = [
                b for b in unit_ends
                if (b - start) >= min_clip_seconds and (b - start) <= max_clip_seconds
            ]
            if not valid_ends:
                valid_ends = [
                    b for b in all_ends
                    if (b - start) >= min_clip_seconds and (b - start) <= max_clip_seconds
                ]
            if valid_ends:
                end = min(valid_ends)
                t["_end_aligned"] = end in unit_ends

        # Hard cap at max_clip_seconds using sentence end
        if (end - start) > max_clip_seconds:
            valid_ends = [b for b in unit_ends if b > start and (b - start) <= max_clip_seconds]
            if not valid_ends:
                valid_ends = [b for b in all_ends if b > start and (b - start) <= max_clip_seconds]
            if valid_ends:
                end = max(valid_ends)
                t["_end_aligned"] = end in unit_ends
            else:
                end = min(total_duration, round(start + max_clip_seconds, 2))

        dur = round(end - start, 2)
        if dur < 3.0:
            continue

        # Gather segments inside clip
        clip_segs = [s for s in segments if float(s["end"]) > start and float(s["start"]) < end]
        if not clip_segs:
            continue

        clip_text = " ".join(s["text"] for s in clip_segs)
        clip_words = clip_text.split()
        speech_covered = sum(
            max(0.0, min(end, float(s["end"])) - max(start, float(s["start"])))
            for s in clip_segs
        )

        # 8-factor quality scoring
        importance = clamp(float(t.get("importance", 0.8)))
        confidence = clamp(float(t.get("confidence", 0.85)))
        topic_relevance = round((0.7 * importance) + (0.3 * confidence), 3)

        context_completeness = 1.0 if (t.get("_start_aligned") and t.get("_end_aligned")) else (0.75 if (t.get("_start_aligned") or t.get("_end_aligned")) else 0.5)
        transcript_quality = clamp(speech_covered / max(1.0, dur))

        kws = [k.lower() for k in (t.get("keywords") or []) if isinstance(k, str) and k.strip()]
        lower_clip = clip_text.lower()
        if kws:
            matched_kws = sum(1 for kw in kws if kw in lower_clip)
            keyword_relevance = clamp(matched_kws / len(kws), 0.3, 1.0)
        else:
            keyword_relevance = 0.65

        key_points = t.get("key_points") or []
        sentence_count = len([s for s in re.split(r"[.!?]+", clip_text) if len(s.strip()) > 6])
        explanation_completeness = clamp((0.5 if len(clip_words) >= 18 else 0.25) + (0.25 if sentence_count >= 2 else 0.1) + (0.25 if len(key_points) >= 2 else 0.1))

        words_per_sec = len(clip_words) / max(1.0, dur)
        speech_activity = clamp((words_per_sec - 0.8) / 2.2)

        scenes_inside = sum(1 for sc in scenes if start <= sc <= end)
        has_start_scene = any(abs(sc - start) <= 3.0 for sc in scenes)
        scene_change = 1.0 if has_start_scene else (min(1.0, scenes_inside / 4.0) * 0.7 if scenes else 0.5)

        if min_clip_seconds <= dur <= max_clip_seconds:
            duration_suitability = 1.0
        elif dur < min_clip_seconds:
            duration_suitability = clamp(dur / max(1.0, float(min_clip_seconds)), 0.3, 0.95)
        else:
            duration_suitability = 0.6

        score = round(
            (0.28 * topic_relevance)
            + (0.16 * context_completeness)
            + (0.12 * transcript_quality)
            + (0.10 * keyword_relevance)
            + (0.12 * explanation_completeness)
            + (0.08 * speech_activity)
            + (0.06 * scene_change)
            + (0.08 * duration_suitability),
            3,
        )

        quality_breakdown = {
            "topic_relevance": round(topic_relevance, 2),
            "context_completeness": round(context_completeness, 2),
            "transcript_quality": round(transcript_quality, 2),
            "keyword_relevance": round(keyword_relevance, 2),
            "explanation_completeness": round(explanation_completeness, 2),
            "speech_activity": round(speech_activity, 2),
            "scene_change": round(scene_change, 2),
            "duration_suitability": round(duration_suitability, 2),
        }

        ai_reason = (t.get("reason") or "").strip()
        rationale = f"Quality {int(round(score * 100))}% (sentence-aligned, {len(clip_words)} words, {dur:.1f}s)."
        full_reason = f"{ai_reason} — {rationale}" if ai_reason else rationale

        candidates.append({
            "topic": t.get("topic", "Key Insight"),
            "subtopic": t.get("subtopic", ""),
            "start": round(start, 2),
            "end": round(end, 2),
            "duration": dur,
            "original_duration": dur,
            "adjusted_duration": dur,
            "speed": 1.0,
            "preserve_pitch": True,
            "speed_processed": False,
            "importance": round(importance, 2),
            "confidence": round(confidence, 2),
            "energy": round(speech_activity, 2),
            "scene_boost": round(scene_change, 2),
            "score": score,
            "reason": full_reason,
            "quality_breakdown": quality_breakdown,
            "title": t.get("title", "Key Highlight"),
            "hook": t.get("hook", ""),
            "caption": t.get("caption", ""),
            "hashtags": t.get("hashtags", []),
            "keywords": t.get("keywords", []),
            "key_points": key_points,
        })

    # Rank descending by composite quality score
    candidates.sort(key=lambda c: c["score"], reverse=True)

    # Deduplicate overlapping (>30% of shorter clip) or duplicate identical clips
    selected: List[Dict[str, Any]] = []
    for cand in candidates:
        overlap = False
        for s in selected:
            overlap_start = max(cand["start"], s["start"])
            overlap_end = min(cand["end"], s["end"])
            if overlap_end > overlap_start:
                overlap_dur = overlap_end - overlap_start
                shorter_dur = max(0.1, min(cand["duration"], s["duration"]))
                if overlap_dur > (0.30 * shorter_dur):
                    overlap = True
                    break
        if not overlap:
            selected.append(cand)
        if len(selected) >= max_clips:
            break

    selected.sort(key=lambda c: c["start"])
    for idx, c in enumerate(selected, 1):
        c["id"] = f"clip_{idx}"

    return selected


def generate_clip_srt(
    clip_start: float,
    clip_end: float,
    segments: List[Dict[str, Any]],
    output_srt_path: Path,
    speed: float = 1.0
) -> str:
    """Generate localized SubRip SRT file with timestamps offset to clip start and scaled by speed."""
    spd = validate_speed(speed)
    lines = []
    idx = 1
    clip_dur = clip_end - clip_start

    for seg in segments:
        s_start = float(seg["start"])
        s_end = float(seg["end"])
        if s_end > clip_start and s_start < clip_end:
            local_start = max(0.0, s_start - clip_start) / spd
            local_end = min(clip_dur, s_end - clip_start) / spd
            if local_end > local_start:
                lines.append(f"{idx}")
                lines.append(f"{seconds_to_srt_time(local_start)} --> {seconds_to_srt_time(local_end)}")
                lines.append(seg["text"])
                lines.append("")
                idx += 1

    srt_content = "\n".join(lines)
    output_srt_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_srt_path, "w", encoding="utf-8") as f:
        f.write(srt_content)

    return srt_content


def render_thumbnail(
    source_media: Path,
    timestamp: float,
    output_thumb_path: Path,
    width: int = 1080,
    height: int = 1920
) -> bool:
    """Extract a crisp preview thumbnail using FFmpeg."""
    output_thumb_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        settings.FFMPEG_BIN,
        "-y",
        "-ss", f"{timestamp:.2f}",
        "-i", str(source_media),
        "-vframes", "1",
        "-q:v", "2",
        str(output_thumb_path)
    ]
    code, _, _ = run_subprocess(cmd, timeout=30)
    return code == 0 and output_thumb_path.exists()


def render_video_clip_with_details(
    input_video: Path,
    start: float,
    end: float,
    platform_id: str,
    output_path: Path,
    reframe_mode: str = "blur",
    speed: float = 1.0,
    preserve_pitch: bool = True,
) -> Dict[str, Any]:
    """Render platform-reframed video clip with speed control and ffprobe verification."""
    return apply_speed_to_media(
        input_path=input_video,
        output_path=output_path,
        speed=speed,
        preserve_pitch=preserve_pitch,
        start=start,
        end=end,
        platform_id=platform_id,
        reframe_mode=reframe_mode,
    )


def render_video_clip_for_platform(
    input_video: Path,
    start: float,
    end: float,
    platform_id: str,
    output_path: Path,
    reframe_mode: str = "blur",
    source_width: int = 1920,
    source_height: int = 1080,
    speed: float = 1.0,
    preserve_pitch: bool = True,
) -> Tuple[bool, Optional[str], bool]:
    """Backwards-compatible platform clip renderer returning (success, error_message, is_trimmed)."""
    res = render_video_clip_with_details(
        input_video=input_video,
        start=start,
        end=end,
        platform_id=platform_id,
        output_path=output_path,
        reframe_mode=reframe_mode,
        speed=speed,
        preserve_pitch=preserve_pitch,
    )
    return bool(res.get("success")), res.get("error"), bool(res.get("trimmed", False))


def render_audio_clip_and_audiogram(
    input_audio: Path,
    start: float,
    end: float,
    platform_id: str,
    output_mp3_path: Path,
    output_video_path: Path,
    speed: float = 1.0,
    preserve_pitch: bool = True,
) -> Tuple[bool, Optional[str]]:
    """
    Render audio mode clips with optional speed control:
    1. Trimmed mp3 clip
    2. Animated waveform video (FFmpeg showwaves) tailored to platform dimensions
    """
    spd = validate_speed(speed)
    output_mp3_path.parent.mkdir(parents=True, exist_ok=True)
    output_video_path.parent.mkdir(parents=True, exist_ok=True)
    spec = PLATFORM_SPECS.get(platform_id, PLATFORM_SPECS["instagram"])
    target_w = spec["width"]
    target_h = spec["height"]

    orig_dur = max(0.5, float(end) - float(start))
    max_sec = float(spec["max_seconds"])
    read_dur = min(orig_dur, max_sec * spd) if (orig_dur / spd) > max_sec else orig_dur
    out_dur = read_dur / spd

    src_meta = probe_media(input_audio)
    atempo_chain = build_atempo_filters(
        spd,
        preserve_pitch=preserve_pitch,
        sample_rate=int(src_meta.get("sample_rate") or 44100),
    )
    audio_filter = f"asetpts=PTS-STARTPTS,{atempo_chain}" if atempo_chain else "asetpts=PTS-STARTPTS"

    # 1. MP3 clip
    mp3_cmd = [
        settings.FFMPEG_BIN,
        "-y",
        "-threads", str(settings.FFMPEG_THREADS),
        "-ss", f"{start:.3f}",
        "-t", f"{read_dur:.3f}",
        "-i", str(input_audio),
        "-af", audio_filter,
        "-c:a", "libmp3lame",
        "-b:a", "192k",
        str(output_mp3_path)
    ]
    run_subprocess(mp3_cmd, timeout=90)

    # 2. Waveform video with mocha/caramel palette
    wave_filter = (
        f"color=c=0x2A1810:s={target_w}x{target_h}:d={out_dur:.3f}[bg];"
        f"[0:a]{audio_filter},asplit=2[aud_wave][aud_out];"
        f"[aud_wave]showwaves=s={target_w}x300:mode=line:colors=0xC98B5B[wave];"
        f"[bg][wave]overlay=0:(H-h)/2[outv]"
    )
    video_cmd = [
        settings.FFMPEG_BIN,
        "-y",
        "-threads", str(settings.FFMPEG_THREADS),
        "-ss", f"{start:.3f}",
        "-t", f"{read_dur:.3f}",
        "-i", str(input_audio),
        "-filter_complex", wave_filter,
        "-map", "[outv]",
        "-map", "[aud_out]",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        str(output_video_path)
    ]
    code, _, stderr = run_subprocess(video_cmd, timeout=180)
    if code != 0 or not output_video_path.exists():
        return False, f"Audiogram render error: {stderr[:200]}"

    return True, None
