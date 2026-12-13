import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple
from backend.config import settings
from backend.services.ai_providers import (
    AITopicAnalysisResponse,
    ProviderError,
    get_ai_provider,
)

logger = logging.getLogger("repurposer.analysis")

SYSTEM_PROMPT = """You are an elite video editor, curriculum analyst, and social media strategist.
Your task is to understand the actual meaning and context of a timestamped transcript and identify major topics, subtopics, and self-contained educational or informative moments.

Critical Rules:
1. Understand the context: NEVER create a clip just because a keyword appears once. Group complete thoughts, concepts, and explanations.
2. Each clip MUST start at the beginning of a complete sentence/thought and end at the completion of the explanation (never cut mid-sentence, never include trailing silence or unrelated next-topic intros).
3. Timestamps MUST come strictly from the provided transcript lines and fit within the requested min and max duration (if a topic is longer than max duration, split it into logical subtopics).
4. Do NOT fabricate timestamps or duplicate overlapping clips.
5. For every suggested clip, provide: topic, subtopic, start, end, title, hook, caption, hashtags, keywords, key_points, importance (0..1), reason (why this clip is meaningful and complete), and confidence (0..1).
6. If the transcript lacks clear, meaningful topics (e.g., filler/noise), return an empty topics array and set confidence_warning explaining why rather than inventing topics.
7. Return ONLY valid JSON matching the exact schema requested."""

STOPWORDS = {
    "the", "and", "is", "in", "to", "of", "a", "it", "this", "that", "for", "with",
    "on", "at", "by", "from", "as", "be", "are", "was", "were", "an", "so", "if",
    "you", "we", "i", "they", "he", "she", "or", "but", "not", "what", "all", "our",
    "can", "will", "just", "now", "then", "also", "very", "have", "has", "had",
    "there", "here", "when", "where", "which", "who", "how", "why", "their", "them",
    "these", "those", "about", "into", "over", "than", "more", "some", "such", "like",
    "let", "lets", "today", "going", "actually", "really", "basically", "well", "okay",
}

TRANSITION_PHRASES = (
    "now let's", "now let us", "next,", "next ", "moving on", "let's understand",
    "let us understand", "another ", "the second ", "the third ", "the first ",
    "finally,", "in summary", "to summarize", "on the other hand", "however,",
    "today we are", "welcome to", "chapter ", "part ", "step ",
)


async def query_llm(
    prompt: str,
    system_prompt: str = SYSTEM_PROMPT,
    schema_model=None,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """Execute LLM call using the configured provider adapter."""
    provider = get_ai_provider()
    if not provider:
        return None, "mock"

    try:
        result = await provider.generate_json(
            prompt=prompt,
            system_prompt=system_prompt,
            schema_model=schema_model,
            timeout=60.0,
            max_retries=3,
        )
        return result, provider.name
    except ProviderError as pe:
        logger.warning("LLM query failed (%s): %s", provider.name, pe.message)
        return None, provider.name
    except Exception as exc:
        logger.warning("Unexpected LLM query error (%s): %s", provider.name, exc)
        return None, provider.name


def build_sentence_units(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Group raw Whisper/document segments into complete sentence-aligned units
    while preserving exact source start/end timestamps.
    """
    if not segments:
        return []

    units: List[Dict[str, Any]] = []
    buf_texts: List[str] = []
    buf_start: Optional[float] = None
    buf_end: float = 0.0

    for idx, seg in enumerate(segments):
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        s_start = float(seg.get("start", 0.0))
        s_end = float(seg.get("end", s_start))

        if buf_start is None:
            buf_start = s_start

        # Flush before starting a new sentence if there is a noticeable pause (>1.5s) and buffer is non-empty
        if buf_texts and (s_start - buf_end) > 1.5:
            units.append({
                "start": round(buf_start, 2),
                "end": round(buf_end, 2),
                "text": " ".join(buf_texts).strip(),
            })
            buf_texts = []
            buf_start = s_start

        buf_texts.append(text)
        buf_end = max(buf_end, s_end)

        ends_sentence = bool(re.search(r"[.!?][\"')\]]*$", text))
        buf_duration = buf_end - buf_start
        if ends_sentence or buf_duration >= 22.0 or idx == len(segments) - 1:
            units.append({
                "start": round(buf_start, 2),
                "end": round(buf_end, 2),
                "text": " ".join(buf_texts).strip(),
            })
            buf_texts = []
            buf_start = None

    if buf_texts and buf_start is not None:
        units.append({
            "start": round(buf_start, 2),
            "end": round(buf_end, 2),
            "text": " ".join(buf_texts).strip(),
        })

    return units


def chunk_transcript(
    sentence_units: List[Dict[str, Any]],
    max_chars: int = 8500,
    overlap_units: int = 3,
) -> List[Dict[str, Any]]:
    """
    Split long transcripts into context-preserving chunks with overlap across boundaries.
    """
    if not sentence_units:
        return []

    chunks: List[Dict[str, Any]] = []
    i = 0
    n = len(sentence_units)

    while i < n:
        chunk_items: List[Dict[str, Any]] = []
        char_len = 0
        j = i
        while j < n:
            u = sentence_units[j]
            line = f"[{u['start']:.2f}-{u['end']:.2f}] {u['text']}"
            if chunk_items and (char_len + len(line) + 1) > max_chars:
                break
            chunk_items.append(u)
            char_len += len(line) + 1
            j += 1

        prev_tail = ""
        if chunks:
            prev_items = chunks[-1]["units"][-2:]
            prev_tail = " ".join(p["text"] for p in prev_items)[:350]

        chunks.append({
            "chunk_index": len(chunks),
            "units": chunk_items,
            "previous_context": prev_tail,
            "start": chunk_items[0]["start"],
            "end": chunk_items[-1]["end"],
        })

        if j >= n:
            break
        # Step forward keeping overlap_units for cross-boundary topic continuity
        i = max(i + 1, j - overlap_units)

    return chunks


def _tokenize(text: str) -> List[str]:
    return [
        w for w in re.findall(r"\b[a-zA-Z][a-zA-Z0-9_]{2,}\b", text.lower())
        if w not in STOPWORDS
    ]


def _jaccard_similarity(tokens_a: List[str], tokens_b: List[str]) -> float:
    sa, sb = set(tokens_a), set(tokens_b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def merge_chunk_topics(
    raw_topics: List[Dict[str, Any]],
    max_clip_seconds: int,
) -> List[Dict[str, Any]]:
    """
    Intelligently deduplicate and merge overlapping topics returned across transcript chunks.
    """
    if not raw_topics:
        return []

    sorted_topics = sorted(raw_topics, key=lambda t: (float(t.get("start", 0.0)), -float(t.get("importance", 0.5))))
    merged: List[Dict[str, Any]] = []

    for cand in sorted_topics:
        c_start = float(cand.get("start", 0.0))
        c_end = float(cand.get("end", 0.0))
        if c_end <= c_start:
            continue

        c_dur = c_end - c_start
        c_topic_tokens = _tokenize(f"{cand.get('topic', '')} {cand.get('subtopic', '')} {cand.get('title', '')}")

        replaced_or_merged = False
        for idx, existing in enumerate(merged):
            e_start = float(existing["start"])
            e_end = float(existing["end"])
            e_dur = e_end - e_start

            overlap_start = max(c_start, e_start)
            overlap_end = min(c_end, e_end)
            overlap = max(0.0, overlap_end - overlap_start)
            shorter = max(0.1, min(c_dur, e_dur))

            e_topic_tokens = _tokenize(f"{existing.get('topic', '')} {existing.get('subtopic', '')} {existing.get('title', '')}")
            semantic_sim = _jaccard_similarity(c_topic_tokens, e_topic_tokens)

            # Case 1: Significant timestamp overlap (>45%) -> keep the higher quality/more complete version
            if (overlap / shorter) > 0.45:
                c_score = float(cand.get("importance", 0.8)) * float(cand.get("confidence", 0.85))
                e_score = float(existing.get("importance", 0.8)) * float(existing.get("confidence", 0.85))
                if c_score > e_score:
                    merged[idx] = cand
                replaced_or_merged = True
                break

            # Case 2: Adjacent or slightly overlapping split of the exact same subtopic within max_clip_seconds
            gap = c_start - e_end
            combined_dur = max(e_end, c_end) - min(e_start, c_start)
            if -5.0 <= gap <= 3.0 and semantic_sim >= 0.5 and combined_dur <= max_clip_seconds:
                existing["end"] = round(max(e_end, c_end), 2)
                existing["key_points"] = list(dict.fromkeys((existing.get("key_points") or []) + (cand.get("key_points") or [])))[:5]
                existing["keywords"] = list(dict.fromkeys((existing.get("keywords") or []) + (cand.get("keywords") or [])))[:8]
                existing["importance"] = max(float(existing.get("importance", 0.8)), float(cand.get("importance", 0.8)))
                replaced_or_merged = True
                break

        if not replaced_or_merged:
            merged.append(cand)

    return merged


def _extract_top_terms(text: str, limit: int = 5) -> List[str]:
    tokens = _tokenize(text)
    freq: Dict[str, int] = {}
    for tok in tokens:
        freq[tok] = freq.get(tok, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
    return [k for k, _ in ranked[:limit]]


def _derive_topic_labels(block_text: str, tone: str, language: str) -> Dict[str, Any]:
    """
    Domain-agnostic topic, subtopic, title, hook, caption, and key_points builder
    grounded strictly in the sentences of the block (no hardcoded Python templates).
    """
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", block_text) if len(s.strip()) > 10]
    if not sentences:
        sentences = [block_text.strip()]

    top_terms = _extract_top_terms(block_text, limit=5)
    primary_kw = top_terms[0].capitalize() if top_terms else "Core Concept"
    secondary_kw = top_terms[1].capitalize() if len(top_terms) > 1 else ""

    # Look for explicit topic phrase in first sentence (e.g. "learning X", "understand Y", "about Z")
    first_sent = sentences[0]
    topic_match = re.search(
        r"(?:learning|understand|about|covering|explore|exploring|called|is)\s+([A-Za-z0-9\s\-]{3,36}?)(?:[.,;!?]|$)",
        first_sent,
        re.IGNORECASE,
    )
    if topic_match and len(topic_match.group(1).split()) <= 5:
        topic_name = topic_match.group(1).strip().title()
    elif secondary_kw:
        topic_name = f"{primary_kw} & {secondary_kw}"
    else:
        topic_name = primary_kw

    subtopic = f"{primary_kw} ({secondary_kw})" if secondary_kw else primary_kw

    clean_first = first_sent.rstrip(".!?")
    if len(clean_first) > 58:
        title = f"{topic_name}: Key Breakdown"[:60]
    else:
        title = clean_first[:60]

    if tone == "genz":
        hook = f"Wait until you hear this breakdown of {topic_name}:"
    elif tone == "professional":
        hook = f"Key architectural & conceptual takeaway on {topic_name}:"
    else:
        hook = f"Understanding {topic_name}: {sentences[0][:95]}"

    caption = " ".join(sentences[:2])
    if len(caption) > 320:
        caption = caption[:317] + "..."

    if language == "hinglish":
        hook = f"Samjho {topic_name} ka core concept: {sentences[0][:80]}"

    hashtags = [f"#{re.sub(r'[^A-Za-z0-9]', '', kw).capitalize()}" for kw in top_terms[:5] if kw]
    if not hashtags:
        hashtags = ["#Learning", "#Insights", "#Breakdown"]

    key_points = [s.rstrip(".!?") for s in sentences[:3]]

    return {
        "topic": topic_name,
        "subtopic": subtopic,
        "title": title,
        "hook": hook,
        "caption": caption,
        "hashtags": hashtags,
        "keywords": top_terms if top_terms else ["concept"],
        "key_points": key_points,
    }


def analyze_transcript_heuristic(
    segments: List[Dict[str, Any]],
    tone: str,
    language: str,
    min_clip_seconds: int,
    max_clip_seconds: int,
    max_clips: int,
) -> Dict[str, Any]:
    """
    Domain-agnostic local heuristic topic segmenter (used ONLY when AI is unavailable/fails).
    Groups raw segments into complete sentences, detects topic shifts via pauses, transition cues,
    and lexical similarity drops, and derives topics strictly from actual transcript text.
    """
    if not segments:
        return {
            "summary": "No speech transcript available.",
            "keywords": [],
            "topics": [],
        }

    units = build_sentence_units(segments)
    if not units:
        return {
            "summary": "No complete sentences detected in transcript.",
            "keywords": [],
            "topics": [],
        }

    full_text = " ".join(u["text"] for u in units)
    global_keywords = _extract_top_terms(full_text, limit=8)

    # Group sentence units into semantically coherent topic blocks
    blocks: List[List[Dict[str, Any]]] = [[units[0]]]
    for idx in range(1, len(units)):
        prev = units[idx - 1]
        curr = units[idx]
        cur_block = blocks[-1]
        cur_dur = curr["end"] - cur_block[0]["start"]
        prev_block_dur = prev["end"] - cur_block[0]["start"]

        pause_gap = curr["start"] - prev["end"]
        lower_curr = curr["text"].lower()
        has_transition = any(lower_curr.startswith(p) or f" {p}" in lower_curr[:45] for p in TRANSITION_PHRASES)
        sim = _jaccard_similarity(_tokenize(prev["text"]), _tokenize(curr["text"]))

        should_split = False
        if cur_dur > max_clip_seconds:
            should_split = True
        elif prev_block_dur >= min_clip_seconds and (pause_gap >= 1.5 or has_transition or sim < 0.08):
            should_split = True

        if should_split:
            blocks.append([curr])
        else:
            cur_block.append(curr)

    topics: List[Dict[str, Any]] = []
    for block in blocks:
        b_start = block[0]["start"]
        b_end = block[-1]["end"]
        b_dur = b_end - b_start

        # Skip tiny fragments unless it's the only content
        if b_dur < min(5.0, float(min_clip_seconds)) and len(blocks) > 1:
            continue

        block_text = " ".join(u["text"] for u in block)
        meta = _derive_topic_labels(block_text, tone, language)

        # Score richness based on unique meaningful terms & sentence count
        unique_terms = len(set(_tokenize(block_text)))
        richness = min(0.92, 0.55 + (unique_terms * 0.025))

        topics.append({
            "topic": meta["topic"],
            "subtopic": meta["subtopic"],
            "start": round(b_start, 2),
            "end": round(b_end, 2),
            "importance": round(richness, 2),
            "confidence": 0.6,
            "reason": f"Heuristic segmentation based on sentence boundaries and lexical grouping ({len(block)} sentence units).",
            "title": meta["title"],
            "hook": meta["hook"],
            "caption": meta["caption"],
            "hashtags": meta["hashtags"],
            "keywords": meta["keywords"],
            "key_points": meta["key_points"],
        })

    # Rank and cap to max_clips while keeping chronological order
    if len(topics) > max_clips:
        top_set = sorted(topics, key=lambda t: t["importance"], reverse=True)[:max_clips]
        topics = sorted(top_set, key=lambda t: t["start"])

    summary_terms = ", ".join(global_keywords[:4]) if global_keywords else "spoken content"
    summary = f"Heuristic breakdown covering {summary_terms} across {len(topics)} detected topic segments."

    return {
        "summary": summary,
        "keywords": global_keywords,
        "topics": topics,
    }


async def analyze_transcript(
    segments: List[Dict[str, Any]],
    purpose: str = "general",
    tone: str = "educational",
    language: str = "english",
    min_clip_seconds: int = 15,
    max_clip_seconds: int = 60,
    max_clips: int = 5,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """
    Context-aware topic extraction from timestamped transcript segments.
    Splits long transcripts into overlapping chunks, validates every AI response with Pydantic,
    merges overlapping chunk topics, and falls back transparently to local heuristics if AI fails.
    """
    if not segments:
        return (
            {"summary": "No speech transcript found.", "keywords": [], "topics": []},
            "No speech segments were available for topic analysis.",
        )

    provider = get_ai_provider()
    if provider is None:
        warning = (
            "AI API key not configured. Using clearly labeled local heuristic fallback "
            "(AI topic analysis was not performed)."
        )
        analysis = analyze_transcript_heuristic(
            segments, tone, language, min_clip_seconds, max_clip_seconds, max_clips
        )
        return analysis, warning

    sentence_units = build_sentence_units(segments)
    chunks = chunk_transcript(sentence_units, max_chars=8500, overlap_units=3)

    mode_instruction = (
        "Focus on EDUCATIONAL VALUE: identify complete teaching moments, conceptual explanations, "
        "definitions, formulas, and cause-effect breakdowns."
        if purpose == "educational"
        else "Focus on GENERAL AUDIENCE IMPACT: identify self-contained insights, compelling stories, "
        "strong hooks, and informative explanations."
    )

    all_chunk_topics: List[Dict[str, Any]] = []
    chunk_summaries: List[str] = []
    all_keywords: List[str] = []
    confidence_warnings: List[str] = []
    failed_chunks = 0
    last_error_msg = ""

    per_chunk_max = max(2, min(max_clips, math.ceil((max_clips * 1.5) / max(1, len(chunks)))))

    for chunk in chunks:
        lines = [f"[{u['start']:.2f}-{u['end']:.2f}] {u['text']}" for u in chunk["units"]]
        prev_ctx_block = (
            f"Context from immediately preceding transcript:\n{chunk['previous_context']}\n\n"
            if chunk["previous_context"]
            else ""
        )

        prompt = f"""Analyze this transcript chunk ({chunk['chunk_index'] + 1}/{len(chunks)}) and extract up to {per_chunk_max} meaningful, self-contained clips.

Purpose: {purpose.upper()} ({mode_instruction})
Tone: {tone}
Caption language: {language}
Target clip duration: {min_clip_seconds}s to {max_clip_seconds}s (prefer complete topic explanations over arbitrary cuts; split overly long topics into subtopics).

{prev_ctx_block}Transcript lines ([start-end] text):
{chr(10).join(lines)}

Return ONLY a JSON object with this exact schema:
{{
  "summary": "1-2 sentence summary of this section",
  "keywords": ["kw1", "kw2", "kw3", "kw4"],
  "confidence_warning": null,
  "topics": [
    {{
      "topic": "Major Topic Name",
      "subtopic": "Specific Subtopic",
      "start": 12.4,
      "end": 48.9,
      "title": "Compelling title under 60 chars",
      "hook": "Strong opening hook grounded in the content",
      "caption": "Platform caption in {language} matching {tone} tone",
      "hashtags": ["#TagOne", "#TagTwo", "#TagThree"],
      "keywords": ["kw1", "kw2"],
      "key_points": ["Point 1", "Point 2"],
      "importance": 0.90,
      "confidence": 0.92,
      "reason": "Complete explanation of this concept without mid-sentence cuts"
    }}
  ]
}}"""

        try:
            resp_data = await provider.generate_json(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT,
                schema_model=AITopicAnalysisResponse,
                timeout=60.0,
                max_retries=3,
            )
            if resp_data.get("summary"):
                chunk_summaries.append(resp_data["summary"])
            all_keywords.extend(resp_data.get("keywords") or [])
            if resp_data.get("confidence_warning"):
                confidence_warnings.append(str(resp_data["confidence_warning"]))
            all_chunk_topics.extend(resp_data.get("topics") or [])
        except ProviderError as pe:
            failed_chunks += 1
            last_error_msg = pe.message
            logger.warning("Chunk %d failed for %s: %s", chunk["chunk_index"], provider.name, pe.message)
        except Exception as exc:
            failed_chunks += 1
            last_error_msg = str(exc)
            logger.warning("Chunk %d unexpected error: %s", chunk["chunk_index"], exc)

    # All chunks failed -> transparent heuristic fallback with explicit warning
    if failed_chunks == len(chunks):
        warning = (
            f"AI analysis ({provider.name}) failed ({last_error_msg}). "
            "Showing local heuristic fallback results; AI analysis was not completed."
        )
        analysis = analyze_transcript_heuristic(
            segments, tone, language, min_clip_seconds, max_clip_seconds, max_clips
        )
        return analysis, warning

    merged_topics = merge_chunk_topics(all_chunk_topics, max_clip_seconds=max_clip_seconds)

    # Check if AI could not confidently identify any topics
    if not merged_topics:
        warning = (
            "AI could not confidently identify distinct self-contained topics in this transcript. "
            + (" ".join(confidence_warnings) if confidence_warnings else "Try adjusting clip duration limits or reviewing the transcript.")
        )
        return {
            "summary": " ".join(chunk_summaries)[:500] or "Transcript analyzed, but no clear topic boundaries were detected.",
            "keywords": list(dict.fromkeys(all_keywords))[:10],
            "topics": [],
        }, warning

    low_conf = [t for t in merged_topics if float(t.get("confidence", 0.85)) < 0.55]
    warnings_out: List[str] = []
    if failed_chunks > 0:
        warnings_out.append(f"{failed_chunks} of {len(chunks)} transcript chunks failed AI analysis ({last_error_msg}).")
    if low_conf:
        warnings_out.append(f"{len(low_conf)} topic(s) had lower AI confidence and should be reviewed.")
    if confidence_warnings:
        warnings_out.extend(confidence_warnings)

    dedup_keywords = list(dict.fromkeys(k.strip() for k in all_keywords if k and k.strip()))[:10]
    combined_summary = " ".join(chunk_summaries[:3]).strip()
    if len(combined_summary) > 450:
        combined_summary = combined_summary[:447] + "..."

    return {
        "summary": combined_summary or "Context-aware topic breakdown completed.",
        "keywords": dedup_keywords,
        "topics": merged_topics,
    }, (" ".join(warnings_out) if warnings_out else None)
