import math
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from backend.config import settings
from backend.services.platform_formatter import PLATFORM_SPECS
from backend.services.transcription import probe_media
from backend.utils.file_utils import run_subprocess

MIN_SPEED = 0.25
MAX_SPEED = 4.0

SPEED_PRESETS: List[Dict[str, Any]] = [
    {"speed": 0.25, "label": "0.25x", "mode": "Ultra Slow Motion"},
    {"speed": 0.5, "label": "0.5x", "mode": "Slow Motion"},
    {"speed": 0.75, "label": "0.75x", "mode": "Slight Slow Motion"},
    {"speed": 1.0, "label": "1x", "mode": "Normal"},
    {"speed": 1.25, "label": "1.25x", "mode": "Slight Fast"},
    {"speed": 1.5, "label": "1.5x", "mode": "Fast"},
    {"speed": 2.0, "label": "2x", "mode": "Double Speed"},
    {"speed": 3.0, "label": "3x", "mode": "Triple Speed"},
    {"speed": 4.0, "label": "4x", "mode": "Maximum Fast"},
]

_PRESET_MODE_MAP = {p["speed"]: p["mode"] for p in SPEED_PRESETS}


def validate_speed(speed: Any) -> float:
    """Validate speed is a finite number within [0.25, 4.0]."""
    if isinstance(speed, bool) or speed is None:
        raise ValueError("Invalid speed value: must be a number between 0.25 and 4.0.")
    try:
        val = float(speed)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid speed value '{speed}': must be a number between 0.25 and 4.0.")
    if not math.isfinite(val):
        raise ValueError("Invalid speed value: must be finite.")
    if val < MIN_SPEED or val > MAX_SPEED:
        raise ValueError(f"Speed {val}x is out of supported range ({MIN_SPEED}x to {MAX_SPEED}x).")
    return round(val, 2)


def get_speed_mode_label(speed: float) -> str:
    """Return human-readable mode name for a given speed."""
    rounded = round(float(speed), 2)
    if rounded in _PRESET_MODE_MAP:
        return _PRESET_MODE_MAP[rounded]
    if rounded < 1.0:
        return f"Custom Slow ({rounded}x)"
    return f"Custom Fast ({rounded}x)"


def build_atempo_filters(speed: float, preserve_pitch: bool = True, sample_rate: int = 44100) -> str:
    """
    Build FFmpeg audio speed filter chain.
    - When preserve_pitch=True: chains atempo filters in [0.5, 2.0] to support 0.25x..4.0x
      without altering audio pitch.
    - When preserve_pitch=False: scales sample rate and resamples.
    """
    if abs(speed - 1.0) < 1e-4:
        return ""

    if not preserve_pitch:
        sr = max(8000, int(sample_rate or 44100))
        scaled_sr = max(4000, int(round(sr * speed)))
        return f"asetrate={scaled_sr},aresample={sr}"

    factors: List[float] = []
    remaining = float(speed)
    while remaining > 2.0 + 1e-6:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.5 - 1e-6:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(round(remaining, 4))

    return ",".join(f"atempo={f:g}" for f in factors)


def build_video_setpts_filter(speed: float, reset_start_pts: bool = True) -> str:
    """Build FFmpeg setpts expression for speed adjustment."""
    if abs(speed - 1.0) < 1e-4:
        return "setpts=PTS-STARTPTS" if reset_start_pts else ""
    if reset_start_pts:
        return f"setpts=(PTS-STARTPTS)/{speed:g}"
    return f"setpts=PTS/{speed:g}"


def calculate_speed_preview(
    original_duration: float,
    speed: float,
    platform_id: Optional[str] = None,
    preserve_pitch: bool = True,
) -> Dict[str, Any]:
    """Calculate expected adjusted duration and FFmpeg filter preview without rendering."""
    validated_speed = validate_speed(speed)
    orig_dur = max(0.0, round(float(original_duration), 3))
    expected_dur = round(orig_dur / validated_speed, 3) if orig_dur > 0 else 0.0

    trimmed_for_platform = False
    final_platform_duration = expected_dur
    max_seconds = None
    if platform_id and platform_id in PLATFORM_SPECS:
        max_seconds = float(PLATFORM_SPECS[platform_id]["max_seconds"])
        if expected_dur > max_seconds:
            trimmed_for_platform = True
            final_platform_duration = max_seconds

    return {
        "speed": validated_speed,
        "mode": get_speed_mode_label(validated_speed),
        "original_duration": orig_dur,
        "adjusted_duration": expected_dur,
        "final_platform_duration": round(final_platform_duration, 3),
        "platform_max_seconds": max_seconds,
        "trimmed_for_platform": trimmed_for_platform,
        "preserve_pitch": preserve_pitch,
        "setpts_filter": build_video_setpts_filter(validated_speed),
        "atempo_filter": build_atempo_filters(validated_speed, preserve_pitch=preserve_pitch),
    }


def _build_reframe_video_filter(
    target_w: int,
    target_h: int,
    source_w: int,
    source_h: int,
    reframe_mode: str,
    speed: float,
) -> Tuple[str, bool]:
    """
    Combine optional speed setpts filter with aspect-ratio reframing.
    Returns (filter_string, is_filter_complex).
    """
    speed_expr = build_video_setpts_filter(speed, reset_start_pts=True)
    src_aspect = max(1, source_w) / max(1, source_h)
    target_aspect = target_w / max(1, target_h)
    aspect_diff = abs(src_aspect - target_aspect)

    if aspect_diff < 0.05:
        vf = f"{speed_expr},scale={target_w}:{target_h}"
        return vf, False
    if reframe_mode == "crop":
        vf = f"{speed_expr},scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h}"
        return vf, False

    bw = max(160, (target_w // 4) - ((target_w // 4) % 2))
    bh = max(160, (target_h // 4) - ((target_h // 4) % 2))
    filter_complex = (
        f"[0:v]{speed_expr},split=2[bg_in][fg_in];"
        f"[bg_in]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},boxblur=6:2,scale={target_w}:{target_h}:flags=bilinear[bg];"
        f"[fg_in]scale={target_w}:-2:force_original_aspect_ratio=decrease[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2[outv]"
    )
    return filter_complex, True


def apply_speed_to_media(
    input_path: Path,
    output_path: Path,
    speed: float,
    preserve_pitch: bool = True,
    start: Optional[float] = None,
    end: Optional[float] = None,
    platform_id: Optional[str] = None,
    reframe_mode: str = "blur",
) -> Dict[str, Any]:
    """
    Apply playback speed to a full media file or a time-bounded clip (optionally platform-reframed).
    Handles video+audio, video-only, and audio-only inputs, preserves A/V sync, avoids unnecessary
    re-encoding at 1x when no trim/reframe is requested, and verifies final duration via ffprobe.
    """
    validated_speed = validate_speed(speed)
    if not input_path.exists():
        return {
            "success": False,
            "error": f"Source media file not found: {input_path.name}",
            "speed": validated_speed,
            "speed_processed": False,
        }

    src_meta = probe_media(input_path)
    has_video = bool(src_meta.get("has_video", False))
    has_audio = bool(src_meta.get("has_audio", False))
    if not has_video and not has_audio:
        return {
            "success": False,
            "error": "Source file has neither video nor audio streams.",
            "speed": validated_speed,
            "speed_processed": False,
        }

    src_total_dur = float(src_meta.get("duration") or 0.0)
    clip_start = max(0.0, float(start)) if start is not None else 0.0
    clip_end = float(end) if end is not None else src_total_dur
    if clip_end <= clip_start:
        clip_end = src_total_dur if src_total_dur > clip_start else clip_start + 1.0

    orig_dur = round(clip_end - clip_start, 3)

    # Enforce platform max_seconds on the SPEED-ADJUSTED output duration
    is_trimmed = False
    source_read_dur = orig_dur
    if platform_id and platform_id in PLATFORM_SPECS:
        max_sec = float(PLATFORM_SPECS[platform_id]["max_seconds"])
        projected_dur = orig_dur / validated_speed
        if projected_dur > max_sec:
            is_trimmed = True
            source_read_dur = round(max_sec * validated_speed, 3)

    expected_dur = round(source_read_dur / validated_speed, 3)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    is_full_range = start is None and end is None
    is_normal_speed = abs(validated_speed - 1.0) < 1e-4

    # Avoid unnecessary re-encoding when 1x speed and no reframing or trimming is needed
    if is_normal_speed and is_full_range and platform_id is None:
        if input_path.suffix.lower() == output_path.suffix.lower():
            if input_path.resolve() != output_path.resolve():
                shutil.copy2(input_path, output_path)
            probe_out = probe_media(output_path)
            actual_dur = round(float(probe_out.get("duration") or orig_dur), 3)
            return {
                "success": True,
                "speed": 1.0,
                "mode": get_speed_mode_label(1.0),
                "original_duration": orig_dur,
                "expected_duration": expected_dur,
                "adjusted_duration": actual_dur,
                "video_duration": probe_out.get("video_duration", 0.0),
                "audio_duration": probe_out.get("audio_duration", 0.0),
                "av_sync_diff": round(abs(probe_out.get("video_duration", 0.0) - probe_out.get("audio_duration", 0.0)), 3) if (has_video and has_audio) else 0.0,
                "preserve_pitch": preserve_pitch,
                "speed_processed": False,
                "trimmed": False,
                "reencoded": False,
                "width": probe_out.get("width", src_meta.get("width", 0)),
                "height": probe_out.get("height", src_meta.get("height", 0)),
                "has_video": has_video,
                "has_audio": has_audio,
                "error": None,
            }

    cmd: List[str] = [settings.FFMPEG_BIN, "-y", "-threads", str(settings.FFMPEG_THREADS)]
    if not is_full_range or is_trimmed:
        cmd.extend(["-ss", f"{clip_start:.3f}", "-t", f"{source_read_dur:.3f}"])
    cmd.extend(["-i", str(input_path)])

    atempo_chain = build_atempo_filters(
        validated_speed,
        preserve_pitch=preserve_pitch,
        sample_rate=int(src_meta.get("sample_rate") or 44100),
    )
    audio_filter = f"asetpts=PTS-STARTPTS,{atempo_chain}" if atempo_chain else "asetpts=PTS-STARTPTS"

    # Audio-only processing
    if not has_video and has_audio:
        if atempo_chain:
            cmd.extend(["-af", audio_filter])
        ext = output_path.suffix.lower()
        if ext == ".mp3":
            cmd.extend(["-vn", "-c:a", "libmp3lame", "-b:a", "192k", str(output_path)])
        elif ext == ".wav":
            cmd.extend(["-vn", "-c:a", "pcm_s16le", str(output_path)])
        else:
            cmd.extend(["-vn", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output_path)])

    # Video-only or Video + Audio processing
    else:
        if platform_id and platform_id in PLATFORM_SPECS:
            spec = PLATFORM_SPECS[platform_id]
            target_w = spec["width"]
            target_h = spec["height"]
            v_filter, is_complex = _build_reframe_video_filter(
                target_w=target_w,
                target_h=target_h,
                source_w=int(src_meta.get("width") or 1920),
                source_h=int(src_meta.get("height") or 1080),
                reframe_mode=reframe_mode,
                speed=validated_speed,
            )
        else:
            v_filter = build_video_setpts_filter(validated_speed, reset_start_pts=True)
            is_complex = False

        if is_complex:
            if has_audio:
                full_complex = f"{v_filter};[0:a]{audio_filter}[outa]"
                cmd.extend(["-filter_complex", full_complex, "-map", "[outv]", "-map", "[outa]"])
            else:
                cmd.extend(["-filter_complex", v_filter, "-map", "[outv]"])
        else:
            if v_filter:
                cmd.extend(["-vf", v_filter])
            cmd.extend(["-map", "0:v:0"])
            if has_audio:
                cmd.extend(["-map", "0:a:0"])
                if atempo_chain:
                    cmd.extend(["-af", audio_filter])

        preset = "ultrafast" if settings.FFMPEG_THREADS <= 2 else "veryfast"
        cmd.extend([
            "-c:v", "libx264",
            "-preset", preset,
            "-crf", "22",
            "-pix_fmt", "yuv420p",
        ])
        if has_audio:
            cmd.extend(["-c:a", "aac", "-b:a", "160k"])
        cmd.extend(["-movflags", "+faststart", str(output_path)])

    code, stdout, stderr = run_subprocess(cmd, timeout=600)
    if code != 0 or not output_path.exists():
        return {
            "success": False,
            "error": f"FFmpeg speed processing failed: {stderr[:350]}",
            "speed": validated_speed,
            "original_duration": orig_dur,
            "expected_duration": expected_dur,
            "preserve_pitch": preserve_pitch,
            "speed_processed": False,
        }

    probe_out = probe_media(output_path)
    actual_dur = round(float(probe_out.get("duration") or expected_dur), 3)
    v_dur = float(probe_out.get("video_duration") or 0.0)
    a_dur = float(probe_out.get("audio_duration") or 0.0)
    av_sync_diff = round(abs(v_dur - a_dur), 3) if (has_video and has_audio and v_dur > 0 and a_dur > 0) else 0.0

    return {
        "success": True,
        "speed": validated_speed,
        "mode": get_speed_mode_label(validated_speed),
        "original_duration": orig_dur,
        "expected_duration": expected_dur,
        "adjusted_duration": actual_dur,
        "video_duration": v_dur,
        "audio_duration": a_dur,
        "av_sync_diff": av_sync_diff,
        "preserve_pitch": preserve_pitch,
        "speed_processed": not is_normal_speed,
        "trimmed": is_trimmed,
        "reencoded": True,
        "width": probe_out.get("width", src_meta.get("width", 0)),
        "height": probe_out.get("height", src_meta.get("height", 0)),
        "has_video": probe_out.get("has_video", has_video),
        "has_audio": probe_out.get("has_audio", has_audio),
        "error": None,
    }
