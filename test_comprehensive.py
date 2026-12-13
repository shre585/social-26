import asyncio
import json
import math
import os
import struct
import subprocess
import sys
import wave
from pathlib import Path
from unittest.mock import AsyncMock, patch

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient
from backend.main import app
from backend.config import settings
from backend.services.ai_providers.base_provider import ProviderError
from backend.services.llm_analysis import (
    analyze_transcript,
    analyze_transcript_heuristic,
    build_sentence_units,
    chunk_transcript,
    merge_chunk_topics,
)
from backend.services.speed_processor import (
    apply_speed_to_media,
    build_atempo_filters,
    validate_speed,
)
from backend.services.transcription import probe_media, transcribe_audio_detailed
from backend.services.clip_generator import validate_and_rank

TEST_DIR = PROJECT_ROOT / "outputs" / "test_comprehensive_run"
TEST_DIR.mkdir(parents=True, exist_ok=True)

results = []


def record(case_num: int, name: str, passed: bool, detail: str = ""):
    mark = "✅ PASS" if passed else "❌ FAIL"
    print(f"[{mark}] #{case_num:02d} {name} — {detail}")
    results.append((case_num, name, passed, detail))


def synthesize_educational_video(out_video: Path) -> Path:
    """Create a ~50-65s spoken educational video using Windows SAPI TTS + FFmpeg."""
    if out_video.exists() and probe_media(out_video).get("duration", 0) > 30:
        return out_video

    wav_path = TEST_DIR / "edu_lecture.wav"
    script_text = (
        "Today we are learning Python programming fundamentals. "
        "First, let us understand Python data types. "
        "Python has different built in data types for storing values cleanly. "
        "The first is integer, which stores whole numbers such as forty two or negative ten without any decimal point. "
        "The second is float, which stores decimal values like three point one four for scientific calculations. "
        "Strings are immutable sequences of characters used to represent text data. "
        "Now let us understand functions in Python. "
        "A function is a reusable block of code defined with the def keyword. "
        "Functions accept input parameters, perform a focused operation, and return explicit output values. "
        "Using small single purpose functions prevents duplicated logic and makes testing reliable. "
        "Finally, let us cover conditional logic and loops. "
        "Control flow uses if, elif, and else statements to evaluate boolean conditions cleanly. "
        "For loops iterate over lists, dictionaries, and ranges without manual index tracking. "
        "Always write clear code and verify edge cases in every module you build."
    )

    ps_cmd = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = -1; "
        f"$s.SetOutputToWaveFile('{str(wav_path)}'); "
        f"$s.Speak('{script_text}'); "
        "$s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=True)
    dur = probe_media(wav_path).get("duration", 45.0)

    cmd = [
        settings.FFMPEG_BIN, "-y",
        "-f", "lavfi", "-i", f"testsrc=size=1280x720:rate=25:duration={dur:.2f}",
        "-i", str(wav_path),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest",
        str(out_video),
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return out_video


def synthesize_sine_video(out_video: Path, freq: float = 440.0, duration: float = 12.0) -> Path:
    """Create a 12s video with a pure 440Hz sine tone for pitch preservation & sync testing."""
    cmd = [
        settings.FFMPEG_BIN, "-y",
        "-f", "lavfi", "-i", f"testsrc=size=640x360:rate=25:duration={duration}",
        "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=44100:duration={duration}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest",
        str(out_video),
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return out_video


def synthesize_silent_video(out_video: Path, duration: float = 6.0) -> Path:
    """Create a video with silent audio (no speech)."""
    cmd = [
        settings.FFMPEG_BIN, "-y",
        "-f", "lavfi", "-i", f"color=c=0x2A1810:s=640x360:r=25:d={duration}",
        "-f", "lavfi", "-i", f"anullsrc=channel_layout=mono:sample_rate=16000:d={duration}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "64k",
        "-shortest",
        str(out_video),
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return out_video


def estimate_dominant_freq_hz(media_path: Path) -> float:
    """Extract PCM WAV and estimate dominant audio frequency via zero-crossing rate."""
    wav_tmp = TEST_DIR / f"{media_path.stem}_freq.wav"
    subprocess.run(
        [settings.FFMPEG_BIN, "-y", "-i", str(media_path), "-vn", "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(wav_tmp)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    with wave.open(str(wav_tmp), "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        raw = wf.readframes(n)
    samples = struct.unpack(f"<{n}h", raw)
    # Skip first/last 0.5s fade/padding
    start_i = min(len(samples) // 4, int(sr * 0.5))
    end_i = max(start_i + 1000, len(samples) - int(sr * 0.5))
    window = samples[start_i:end_i]
    crossings = 0
    for idx in range(1, len(window)):
        if (window[idx - 1] < 0 <= window[idx]) or (window[idx - 1] > 0 >= window[idx]):
            crossings += 1
    dur_sec = len(window) / sr
    return round((crossings / 2.0) / max(0.01, dur_sec), 1)


def main():
    print("============================================================")
    print("🧪 RUNNING COMPREHENSIVE 18-CASE VERIFICATION SUITE")
    print("============================================================")

    client = TestClient(app)
    created_job_ids = []

    try:
        # ------------------------------------------------------------------
        # 1. Upload a long educational video
        # ------------------------------------------------------------------
        edu_video = synthesize_educational_video(TEST_DIR / "edu_lecture.mp4")
        edu_meta = probe_media(edu_video)
        with open(edu_video, "rb") as f:
            up_resp = client.post("/api/upload", files={"file": ("edu_lecture.mp4", f, "video/mp4")})
        up_data = up_resp.json()
        job_id = up_data.get("job_id", "")
        if job_id:
            created_job_ids.append(job_id)
        record(
            1,
            "Upload educational video",
            up_resp.status_code == 200 and bool(job_id) and edu_meta["duration"] > 30,
            f"job_id={job_id}, duration={edu_meta['duration']:.2f}s",
        )

        # ------------------------------------------------------------------
        # 2 & 3. Detect topics from transcript & verify meaningful boundaries
        # ------------------------------------------------------------------
        proc_resp = client.post(
            "/api/process",
            json={
                "job_id": job_id,
                "platforms": ["instagram", "youtube", "facebook", "linkedin"],
                "purpose": "educational",
                "tone": "educational",
                "language": "english",
                "max_clips": 5,
                "min_clip_seconds": 10,
                "max_clip_seconds": 35,
                "reframe": "blur",
                "platform_speeds": {
                    "instagram": 1.5,
                    "youtube": 1.0,
                    "facebook": 2.0,
                    "linkedin": 1.0,
                },
            },
        )
        res_resp = client.get(f"/api/results/{job_id}")
        job_json = res_resp.json()
        transcript = job_json.get("transcript", [])
        clips = job_json.get("clips", [])
        units = build_sentence_units(transcript)
        unit_starts = {round(u["start"], 2) for u in units}
        unit_ends = {round(u["end"], 2) for u in units}

        boundary_ok = bool(clips) and all(
            any(abs(c["start"] - us) <= 0.1 for us in unit_starts)
            and any(abs(c["end"] - ue) <= 0.1 for ue in unit_ends)
            and c.get("topic")
            and c.get("reason")
            for c in clips
        )
        record(
            2,
            "Detect topics from transcript",
            proc_resp.status_code == 200 and job_json.get("status") == "completed" and len(clips) >= 1 and len(transcript) >= 3,
            f"provider={job_json.get('ai_provider')}, model={job_json.get('ai_model')}, clips={len(clips)}, segments={len(transcript)}",
        )
        record(
            3,
            "Clips begin and end at meaningful sentence/topic boundaries",
            boundary_ok,
            "; ".join(f"{c['id']}: {c['topic']} [{c['start']}s-{c['end']}s]" for c in clips),
        )

        # ------------------------------------------------------------------
        # 12. Test different speeds for different platforms (from initial render!)
        # ------------------------------------------------------------------
        if clips:
            c0_plat = clips[0].get("platforms", {})
            ig_media = c0_plat.get("instagram", {}).get("media", {})
            yt_media = c0_plat.get("youtube", {}).get("media", {})
            fb_media = c0_plat.get("facebook", {}).get("media", {})
            li_media = c0_plat.get("linkedin", {}).get("media", {})
            multi_plat_ok = (
                abs(ig_media.get("speed", 0) - 1.5) < 0.01
                and abs(yt_media.get("speed", 0) - 1.0) < 0.01
                and abs(fb_media.get("speed", 0) - 2.0) < 0.01
                and abs(li_media.get("speed", 0) - 1.0) < 0.01
                and fb_media.get("adjusted_duration", 999) < yt_media.get("adjusted_duration", 0)
            )
            record(
                12,
                "Different speeds for different platforms",
                multi_plat_ok,
                f"IG={ig_media.get('speed')}x ({ig_media.get('adjusted_duration')}s), YT={yt_media.get('speed')}x ({yt_media.get('adjusted_duration')}s), FB={fb_media.get('speed')}x ({fb_media.get('adjusted_duration')}s)",
            )
        else:
            record(12, "Different speeds for different platforms", False, "No clips generated")

        # ------------------------------------------------------------------
        # 11. Test individual clip speed changes (via /api/speed/preview & /api/speed/apply)
        # ------------------------------------------------------------------
        if clips:
            cid0 = clips[0]["id"]
            prev_resp = client.post("/api/speed/preview", json={"job_id": job_id, "clip_id": cid0, "platform": "instagram", "speed": 2.0})
            apply_resp = client.post("/api/speed/apply", json={"job_id": job_id, "clip_id": cid0, "platform": "instagram", "speed": 2.0, "preserve_pitch": True})
            ap_data = apply_resp.json()
            expected_half = clips[0]["original_duration"] / 2.0
            indiv_ok = (
                prev_resp.status_code == 200
                and apply_resp.status_code == 200
                and abs(ap_data["adjusted_duration"] - expected_half) < 0.8
                and ap_data["speed_processed"] is True
            )
            record(
                11,
                "Individual clip speed change via API",
                indiv_ok,
                f"{cid0}/instagram 2.0x -> orig={ap_data.get('original_duration')}s, adj={ap_data.get('adjusted_duration')}s",
            )
        else:
            record(11, "Individual clip speed change via API", False, "No clips")

        # ------------------------------------------------------------------
        # 4, 5, 6, 7, 8, 9, 10. Speed 0.5x, 1x, 2x, 3x + A/V sync + pitch + ffprobe
        # ------------------------------------------------------------------
        sine_vid = synthesize_sine_video(TEST_DIR / "sine_440.mp4", freq=440.0, duration=12.0)
        base_freq = estimate_dominant_freq_hz(sine_vid)

        speed_cases = [
            (4, 0.5, 24.0),
            (5, 1.0, 12.0),
            (6, 2.0, 6.0),
            (7, 3.0, 4.0),
        ]
        sync_diffs = []
        probe_durations_ok = True

        for case_id, spd, expected_d in speed_cases:
            out_s = TEST_DIR / f"sine_{spd}x.mp4"
            res = apply_speed_to_media(sine_vid, out_s, speed=spd, preserve_pitch=True)
            p_meta = probe_media(out_s)
            dur_ok = res["success"] and abs(p_meta["duration"] - expected_d) <= 0.35
            if not dur_ok:
                probe_durations_ok = False
            v_d = p_meta.get("video_duration", 0.0)
            a_d = p_meta.get("audio_duration", 0.0)
            diff = abs(v_d - a_d)
            sync_diffs.append((spd, diff))
            record(
                case_id,
                f"Test {spd:g}x speed (setpts + chained atempo)",
                dur_ok,
                f"ffprobe duration={p_meta['duration']:.2f}s (expected ~{expected_d:.2f}s), filter={build_atempo_filters(spd, True) or 'copy'}",
            )

        sync_ok = all(d <= 0.25 for _, d in sync_diffs)
        record(
            8,
            "Verify audio-video synchronization across speeds",
            sync_ok,
            ", ".join(f"{s}x diff={d:.3f}s" for s, d in sync_diffs),
        )

        # Case 9: Pitch preservation comparison (preserve_pitch=True vs False at 2x)
        out_2x_pitched = TEST_DIR / "sine_2.0x.mp4"
        out_2x_unpitched = TEST_DIR / "sine_2.0x_nopitch.mp4"
        apply_speed_to_media(sine_vid, out_2x_unpitched, speed=2.0, preserve_pitch=False)
        freq_pitched = estimate_dominant_freq_hz(out_2x_pitched)
        freq_unpitched = estimate_dominant_freq_hz(out_2x_unpitched)
        pitch_ok = abs(freq_pitched - base_freq) <= 25.0 and freq_unpitched > (base_freq * 1.6)
        record(
            9,
            "Verify audio pitch preservation",
            pitch_ok,
            f"1x={base_freq}Hz, 2x(preserve_pitch=True)={freq_pitched}Hz, 2x(preserve_pitch=False)={freq_unpitched}Hz",
        )

        record(
            10,
            "Verify final video durations using ffprobe",
            probe_durations_ok,
            "All 0.5x, 1x, 2x, 3x ffprobe durations matched expected durations within 0.35s",
        )

        # ------------------------------------------------------------------
        # 13. Test missing API keys
        # ------------------------------------------------------------------
        with patch.object(settings, "GEMINI_API_KEY", ""), patch.object(settings, "OPENAI_API_KEY", ""), patch.object(settings, "ANTHROPIC_API_KEY", ""):
            ai_status_missing = client.get("/api/ai/status?verify=false").json()
            ana_missing, warn_missing = asyncio.run(
                analyze_transcript(
                    [{"start": 0.0, "end": 12.0, "text": "Today we learn functions. A function is a reusable block of code."}],
                    min_clip_seconds=5,
                    max_clip_seconds=30,
                )
            )
            missing_ok = (
                ai_status_missing["ai_enabled"] is False
                and ai_status_missing["mode"] == "heuristic_fallback"
                and warn_missing is not None
                and "heuristic fallback" in warn_missing.lower()
            )
            record(
                13,
                "Test missing API keys (transparent heuristic fallback)",
                missing_ok,
                f"mode={ai_status_missing['mode']}, warning='{warn_missing}'",
            )

        # ------------------------------------------------------------------
        # 14. Test invalid AI responses (malformed JSON / schema error)
        # ------------------------------------------------------------------
        class BrokenJSONProvider:
            name = "gemini"
            def is_configured(self): return True
            def get_selected_model(self): return "gemini-3.5-flash"
            async def generate_json(self, **kwargs):
                raise ProviderError("gemini returned malformed JSON.", error_type="invalid_json")

        with patch("backend.services.llm_analysis.get_ai_provider", return_value=BrokenJSONProvider()):
            ana_inv, warn_inv = asyncio.run(
                analyze_transcript(
                    [{"start": 0.0, "end": 18.0, "text": "Integers store whole numbers. Floats store decimals."}],
                    min_clip_seconds=5,
                    max_clip_seconds=30,
                )
            )
            inv_ok = warn_inv is not None and "malformed json" in warn_inv.lower() and "heuristic fallback" in warn_inv.lower()
            record(14, "Test invalid AI responses", inv_ok, f"warning='{warn_inv}'")

        # ------------------------------------------------------------------
        # 15. Test API rate limits and timeouts
        # ------------------------------------------------------------------
        class RateLimitProvider:
            name = "openai"
            def is_configured(self): return True
            def get_selected_model(self): return "gpt-4o-mini"
            async def generate_json(self, **kwargs):
                raise ProviderError("OpenAI API rate limit exceeded.", error_type="rate_limit", status_code=429)

        with patch("backend.services.llm_analysis.get_ai_provider", return_value=RateLimitProvider()):
            ana_rl, warn_rl = asyncio.run(
                analyze_transcript(
                    [{"start": 0.0, "end": 18.0, "text": "Lists store ordered elements. Dictionaries map keys to values."}],
                    min_clip_seconds=5,
                    max_clip_seconds=30,
                )
            )
            rl_ok = warn_rl is not None and "rate limit" in warn_rl.lower()
            record(15, "Test API rate limits and timeouts", rl_ok, f"warning='{warn_rl}'")

        # ------------------------------------------------------------------
        # 16. Test long transcripts (chunking + context preservation + topic merging)
        # ------------------------------------------------------------------
        long_segments = []
        t_cur = 0.0
        for i in range(180):
            txt = f"Segment {i}: Explaining neural networks, gradient descent, and backpropagation step {i}."
            long_segments.append({"start": t_cur, "end": t_cur + 8.0, "text": txt})
            t_cur += 8.0
        long_units = build_sentence_units(long_segments)
        chunks = chunk_transcript(long_units, max_chars=4000, overlap_units=3)
        merged = merge_chunk_topics(
            [
                {"topic": "Gradient Descent", "subtopic": "Backprop", "start": 10.0, "end": 45.0, "importance": 0.9, "confidence": 0.9, "title": "GD 1"},
                {"topic": "Gradient Descent", "subtopic": "Backprop", "start": 12.0, "end": 44.0, "importance": 0.7, "confidence": 0.8, "title": "GD Dup"},
                {"topic": "Neural Networks", "subtopic": "Layers", "start": 60.0, "end": 95.0, "importance": 0.85, "confidence": 0.9, "title": "NN"},
            ],
            max_clip_seconds=60,
        )
        long_ok = len(chunks) >= 3 and bool(chunks[1]["previous_context"]) and len(merged) == 2
        record(
            16,
            "Test long transcripts (chunking, context overlap, topic merge)",
            long_ok,
            f"180 segments -> {len(chunks)} chunks, chunk[1] has prev_context={bool(chunks[1]['previous_context'])}, merged={len(merged)} topics",
        )

        # ------------------------------------------------------------------
        # 17. Test videos with no speech
        # ------------------------------------------------------------------
        silent_vid = synthesize_silent_video(TEST_DIR / "silent_video.mp4", duration=6.0)
        with open(silent_vid, "rb") as f:
            s_up = client.post("/api/upload", files={"file": ("silent_video.mp4", f, "video/mp4")}).json()
        s_jid = s_up["job_id"]
        created_job_ids.append(s_jid)
        client.post("/api/process", json={"job_id": s_jid, "platforms": ["instagram"]})
        s_res = client.get(f"/api/results/{s_jid}").json()
        no_speech_ok = (
            s_res.get("status") == "completed"
            and s_res.get("speech_detected") is False
            and len(s_res.get("transcript", [])) == 0
            and len(s_res.get("clips", [])) == 0
            and bool(s_res.get("warning"))
        )
        record(
            17,
            "Test videos with no speech (no fabricated transcript)",
            no_speech_ok,
            f"speech_detected={s_res.get('speech_detected')}, transcript={len(s_res.get('transcript', []))}, warning='{s_res.get('warning')}'",
        )

        # ------------------------------------------------------------------
        # 18. Test failed FFmpeg processing & invalid speed validation
        # ------------------------------------------------------------------
        bad_speed_resp = client.post("/api/speed/apply", json={"job_id": job_id, "clip_id": "original", "speed": 9.5})
        missing_file_res = apply_speed_to_media(TEST_DIR / "does_not_exist.mp4", TEST_DIR / "out_fail.mp4", speed=2.0)
        corrupt_file = TEST_DIR / "corrupt.mp4"
        corrupt_file.write_bytes(b"not-a-valid-mp4-header")
        corrupt_res = apply_speed_to_media(corrupt_file, TEST_DIR / "corrupt_out.mp4", speed=2.0)

        ffmpeg_fail_ok = (
            bad_speed_resp.status_code in {400, 422}
            and missing_file_res["success"] is False
            and corrupt_res["success"] is False
            and bool(corrupt_res["error"])
        )
        record(
            18,
            "Test failed FFmpeg processing & invalid speed errors",
            ffmpeg_fail_ok,
            f"bad_speed HTTP={bad_speed_resp.status_code}, missing_err='{missing_file_res['error']}', corrupt_err='{corrupt_res['error']}'",
        )

    finally:
        # Clean up test jobs created in uploads/outputs
        for jid in created_job_ids:
            client.delete(f"/api/results/{jid}")

    print("============================================================")
    passed_count = sum(1 for _, _, ok, _ in results if ok)
    total_count = len(results)
    print(f"SUMMARY: {passed_count}/{total_count} TEST CASES PASSED")
    print("============================================================")
    sys.exit(0 if passed_count == total_count else 1)


if __name__ == "__main__":
    main()
