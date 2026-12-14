import gc
import json
import logging
import subprocess
import wave
from pathlib import Path
from typing import Dict, Any, List, Tuple
import numpy as np
from backend.config import settings
from backend.utils.file_utils import run_subprocess

logger = logging.getLogger("repurposer.transcription")


def _parse_fps(raw_rate: str) -> float:
    if not raw_rate or raw_rate == "0/0":
        return 30.0
    if "/" in raw_rate:
        num, den = raw_rate.split("/", 1)
        try:
            n, d = float(num), float(den)
            return round(n / d, 3) if d > 0 else 30.0
        except ValueError:
            return 30.0
    try:
        return float(raw_rate)
    except ValueError:
        return 30.0


def probe_media(file_path: Path) -> Dict[str, Any]:
    """Inspect media file with ffprobe and return duration, dimensions, streams, sample rate, and A/V durations."""
    cmd = [
        settings.FFPROBE_BIN,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(file_path)
    ]
    code, out, err = run_subprocess(cmd, timeout=30)
    if code != 0 or not out:
        return {
            "duration": 0.0,
            "video_duration": 0.0,
            "audio_duration": 0.0,
            "width": 0,
            "height": 0,
            "fps": 0.0,
            "sample_rate": 44100,
            "has_video": False,
            "has_audio": False,
            "format_name": "",
        }

    try:
        data = json.loads(out)
        streams = data.get("streams", [])
        fmt = data.get("format", {})

        duration = float(fmt.get("duration") or 0.0)
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

        width = int(video_stream.get("width", 0)) if video_stream else 0
        height = int(video_stream.get("height", 0)) if video_stream else 0
        fps = _parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate", "")) if video_stream else 0.0
        sample_rate = int(audio_stream.get("sample_rate") or 44100) if audio_stream else 44100

        video_dur = float(video_stream.get("duration") or duration or 0.0) if video_stream else 0.0
        audio_dur = float(audio_stream.get("duration") or duration or 0.0) if audio_stream else 0.0

        if duration == 0.0 and video_dur > 0.0:
            duration = video_dur
        if duration == 0.0 and audio_dur > 0.0:
            duration = audio_dur

        return {
            "duration": round(duration, 4),
            "video_duration": round(video_dur, 4),
            "audio_duration": round(audio_dur, 4),
            "width": width,
            "height": height,
            "fps": fps,
            "sample_rate": sample_rate,
            "has_video": video_stream is not None,
            "has_audio": audio_stream is not None,
            "format_name": fmt.get("format_name", ""),
        }
    except Exception:
        return {
            "duration": 0.0,
            "video_duration": 0.0,
            "audio_duration": 0.0,
            "width": 0,
            "height": 0,
            "fps": 0.0,
            "sample_rate": 44100,
            "has_video": False,
            "has_audio": False,
            "format_name": "",
        }


def extract_audio(input_file: Path, output_wav: Path) -> bool:
    """Extract 16kHz mono PCM wav using FFmpeg for optimal Whisper transcription."""
    meta = probe_media(input_file)
    if not meta.get("has_audio", False):
        return False

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        settings.FFMPEG_BIN,
        "-y",
        "-threads", str(settings.FFMPEG_THREADS),
        "-i", str(input_file),
        "-vn",
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "pcm_s16le",
        str(output_wav)
    ]
    code, out, err = run_subprocess(cmd, timeout=300)
    return code == 0 and output_wav.exists()


def _load_audio_16k_mono(audio_path: Path) -> np.ndarray:
    """
    Load audio as 16kHz mono float32 PCM numpy array without relying on PyAV container options.
    """
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                if wf.getnchannels() == 1 and wf.getframerate() == 16000 and wf.getsampwidth() == 2:
                    frames = wf.readframes(wf.getnframes())
                    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        except Exception:
            pass

    cmd = [
        settings.FFMPEG_BIN,
        "-nostdin",
        "-threads", str(settings.FFMPEG_THREADS),
        "-i", str(audio_path),
        "-vn",
        "-ac", "1",
        "-ar", "16000",
        "-f", "f32le",
        "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300, shell=False)
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"FFmpeg audio decode failed: {proc.stderr.decode('utf-8', errors='replace')[:200]}")
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def transcribe_audio_detailed(wav_path: Path) -> Tuple[List[Dict[str, Any]], str, Dict[str, Any]]:
    """
    Transcribe audio using faster-whisper with honest no-speech reporting.
    Never fabricates fake transcript text for silent or non-speech media.
    """
    if not wav_path.exists():
        return [], "unknown", {
            "speech_detected": False,
            "stt_engine": "none",
            "reason": "No audio track available for speech transcription.",
        }

    meta = probe_media(wav_path)
    if not meta.get("has_audio", False):
        return [], "unknown", {
            "speech_detected": False,
            "stt_engine": "none",
            "reason": "Media contains no audio stream.",
        }

    segments_result: List[Dict[str, Any]] = []
    detected_lang = "en"

    try:
        from faster_whisper import WhisperModel
        audio_array = _load_audio_16k_mono(wav_path)
        if audio_array.size == 0:
            return [], "unknown", {
                "speech_detected": False,
                "stt_engine": "faster-whisper",
                "reason": "Audio stream is empty.",
            }

        model = WhisperModel(
            settings.WHISPER_MODEL,
            device=settings.WHISPER_DEVICE,
            compute_type=settings.WHISPER_COMPUTE,
            cpu_threads=settings.WHISPER_THREADS,
            num_workers=1,
        )
        segments, info = model.transcribe(audio_array, vad_filter=settings.WHISPER_VAD)
        detected_lang = info.language or "en"
        for seg in segments:
            text = (seg.text or "").strip()
            if text:
                segments_result.append({
                    "start": round(float(seg.start), 2),
                    "end": round(float(seg.end), 2),
                    "text": text,
                })

        # Release Whisper model & audio buffer immediately so FFmpeg has full RAM headroom
        del model
        del audio_array
        gc.collect()

        if not segments_result:
            return [], detected_lang, {
                "speech_detected": False,
                "stt_engine": "faster-whisper",
                "reason": "No spoken speech detected in this media.",
            }

        return segments_result, detected_lang, {
            "speech_detected": True,
            "stt_engine": "faster-whisper",
            "reason": None,
        }
    except ImportError:
        logger.warning("faster-whisper is not installed; speech transcription unavailable.")
        return [], "unknown", {
            "speech_detected": False,
            "stt_engine": "unavailable",
            "reason": "faster-whisper is not installed in the current environment.",
        }
    except Exception as exc:
        logger.error("Transcription failed: %s", exc)
        return [], "unknown", {
            "speech_detected": False,
            "stt_engine": "faster-whisper",
            "reason": f"Speech transcription failed: {str(exc)}",
        }


def transcribe_audio(wav_path: Path) -> Tuple[List[Dict[str, Any]], str]:
    """Backwards-compatible wrapper returning (segments, detected_lang)."""
    segments, lang, _ = transcribe_audio_detailed(wav_path)
    return segments, lang
