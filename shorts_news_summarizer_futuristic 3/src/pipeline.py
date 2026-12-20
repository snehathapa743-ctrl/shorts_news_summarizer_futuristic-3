"""Speech transcription and language-preserving news summarization.

The public response contract (source/title/transcript/summary/key_points/language_code)
is intentionally kept compatible with the existing frontend.
"""
from pathlib import Path
from functools import lru_cache
import hashlib
import json
import re
import subprocess
import tempfile
import time
from typing import Optional

BASE_DIR = Path(__file__).resolve().parents[1]
CACHE_DIR = BASE_DIR / ".cache" / "transcripts"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

FILLER_PATTERNS = [
    r"\b(um+|uh+|erm+|you know|i mean|like)\b",
    r"(अ…+|आ…+|मतलब(?: कि)?|यानी कि|है ना)",
]
SENTENCE_SPLIT = re.compile(r"(?<=[.!?।؟])\s+")


def _download_link(url: str, output_dir: Path) -> Path:
    if not url.startswith(("https://", "http://")):
        raise ValueError("Please provide a valid http:// or https:// video URL.")
    output_dir.mkdir(parents=True, exist_ok=True)
    template = str(output_dir / "%(id)s.%(ext)s")
    cmd = ["yt-dlp", "--no-playlist", "--no-warnings", "--retries", "2",
           "--fragment-retries", "2", "-f", "best[height<=720]/best", "-o", template, url]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if result.returncode:
        detail = (result.stderr or result.stdout or "Downloader failed")[-700:]
        raise RuntimeError("Could not download this video. The platform may require login, block automated access, or the link may be unavailable. Try uploading an authorized video file. Details: " + detail)
    found = sorted((p for p in output_dir.iterdir() if p.is_file()),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not found:
        raise RuntimeError("The downloader returned no media file.")
    return found[0]


@lru_cache(maxsize=3)
def _get_whisper_model(model_size: str):
    from faster_whisper import WhisperModel
    return WhisperModel(model_size, device="cpu", compute_type="int8")


def _transcribe(path: Path, model_size: str):
    try:
        model = _get_whisper_model(model_size)
        segments, info = model.transcribe(str(path), vad_filter=True, beam_size=5)
        parts = [s.text.strip() for s in segments if s.text and s.text.strip()]
        transcript = " ".join(parts).strip()
    except Exception as exc:
        msg = str(exc).lower()
        if "ffmpeg" in msg or "avformat" in msg:
            raise RuntimeError("Media/audio extraction failed. Install FFmpeg and try again.") from exc
        raise RuntimeError(f"Speech recognition failed: {str(exc)[:350]}") from exc
    if not transcript:
        raise RuntimeError("No speech was detected. The file may have no audio, very quiet audio, or speech too unclear to recognize.")
    return transcript, getattr(info, "language", None), getattr(info, "language_probability", None)


def _normalise_transcript(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    for pattern in FILLER_PATTERNS:
        text = re.sub(pattern, " ", text, flags=re.IGNORECASE)
    # Remove exact repeated sentences while preserving their first occurrence/order.
    seen, kept = set(), []
    for sentence in SENTENCE_SPLIT.split(text):
        sentence = sentence.strip(" ,;:-")
        if not sentence:
            continue
        key = re.sub(r"[^\w\u0900-\u097F]+", "", sentence.lower())
        if len(key) < 3 or key in seen:
            continue
        seen.add(key)
        kept.append(sentence)
    return " ".join(kept).strip()


def _detect_language(text: str, whisper_code: Optional[str], whisper_probability: Optional[float]):
    """Return dominant Hindi/English code, otherwise the best detected source language."""
    # Script evidence is especially reliable for Hindi.
    devanagari = len(re.findall(r"[\u0900-\u097F]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    total = devanagari + latin
    if total >= 20:
        ratio = devanagari / total
        if ratio >= 0.18:
            return "hi", "script"
        if ratio <= 0.08:
            return "en", "script"
        # Hinglish/mixed speech: dominant alphabet decides, retaining English terms.
        return ("hi" if ratio > 0.5 else "en"), "mixed-script"
    try:
        from langdetect import detect, DetectorFactory
        DetectorFactory.seed = 0
        code = detect(text[:5000])
        if code in {"hi", "en"}:
            return code, "langdetect"
        if code:
            return code, "langdetect"
    except Exception:
        pass
    if whisper_code and (whisper_probability is None or whisper_probability >= 0.35):
        return whisper_code, "whisper"
    raise RuntimeError("The spoken language could not be identified confidently. Please use a clearer/longer clip and try again; no English-language assumption was made.")


def _split_chunks(text: str, max_chars: int = 2200):
    sentences = SENTENCE_SPLIT.split(text)
    chunks, current = [], ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if current:
                chunks.append(current); current = ""
            for start in range(0, len(sentence), max_chars):
                chunks.append(sentence[start:start + max_chars])
            continue
        if current and len(current) + len(sentence) + 1 > max_chars:
            chunks.append(current)
            current = sentence
        else:
            current = (current + " " + sentence).strip()
    if current:
        chunks.append(current)
    return chunks


def _ranked_extractive(text: str, max_words: int) -> str:
    """Conservative fallback: select original sentences; never copy the whole transcript."""
    sentences = [s.strip() for s in SENTENCE_SPLIT.split(text) if len(s.split()) >= 4]
    if len(sentences) < 2:
        raise RuntimeError("The transcript is too short to produce a reliable summary. Try a longer, clearer news clip.")
    # Sentence importance: early context + recurring content words. Keep original wording.
    tokenized = []
    freq = {}
    for s in sentences:
        toks = [t.lower() for t in re.findall(r"[\w\u0900-\u097F]+", s) if len(t) > 2]
        tokenized.append(toks)
        for t in set(toks):
            freq[t] = freq.get(t, 0) + 1
    scored = []
    for i, (s, toks) in enumerate(zip(sentences, tokenized)):
        score = sum(1 + freq[t] for t in set(toks)) / max(1, len(toks)) + (0.35 if i == 0 else 0)
        scored.append((score, i, s))
    selected, count = [], 0
    for _, i, s in sorted(scored, reverse=True):
        n = len(s.split())
        if selected and count + n > max_words:
            continue
        if n > max_words:
            continue
        selected.append((i, s)); count += n
        if count >= max_words:
            break
    selected.sort()
    result = " ".join(s for _, s in selected)
    if not result or len(result.split()) >= len(text.split()) * 0.82:
        raise RuntimeError("The transcript could not be shortened reliably. Please retry with a clearer or longer news clip.")
    return result


@lru_cache(maxsize=1)
def _get_english_summarizer():
    from transformers import pipeline
    return pipeline("summarization", model="sshleifer/distilbart-cnn-12-6", device=-1)


@lru_cache(maxsize=1)
def _get_hindi_summarizer():
    from transformers import pipeline
    return pipeline("summarization", model="csebuetnlp/mT5_multilingual_XLSum", device=-1)


def _run_model(text: str, language_code: str, max_words: int) -> str:
    if language_code == "hi":
        summarizer = _get_hindi_summarizer()
        # mT5 XLSum is multilingual and generates in the input language.
        result = summarizer("summarize: " + text, max_length=min(160, max(55, max_words * 2)),
                            min_length=min(30, max(12, max_words // 3)), do_sample=False,
                            num_beams=4, truncation=True)
    elif language_code == "en":
        summarizer = _get_english_summarizer()
        result = summarizer(text, max_length=min(140, max(40, max_words)),
                            min_length=min(28, max(10, max_words // 3)), do_sample=False,
                            num_beams=4, truncation=True)
    else:
        raise RuntimeError(f"No abstractive summarizer is configured for detected language '{language_code}'.")
    return result[0]["summary_text"].strip()


def _validate_summary(summary: str, transcript: str, language_code: str, max_words: int) -> bool:
    if not summary or len(summary.split()) < 8:
        return False
    source_words = max(1, len(transcript.split()))
    summary_words = len(summary.split())
    if summary_words >= source_words * 0.78:
        return False
    # Ensure language script broadly matches source for Hindi/English.
    letters = re.findall(r"[A-Za-z\u0900-\u097F]", summary)
    if letters:
        devanagari = sum("\u0900" <= c <= "\u097F" for c in letters)
        ratio = devanagari / len(letters)
        if language_code == "hi" and ratio < 0.35:
            return False
        if language_code == "en" and ratio > 0.25:
            return False
    # Guard against numeric details not present in the transcript.
    src_nums = set(re.findall(r"\d+(?:[.,]\d+)?", transcript))
    out_nums = set(re.findall(r"\d+(?:[.,]\d+)?", summary))
    if not out_nums.issubset(src_nums):
        return False
    return True


def summarize_transcript(transcript: str, language_code: str, max_words: int = 90):
    cleaned = _normalise_transcript(transcript)
    if len(cleaned.split()) < 12:
        raise RuntimeError("The transcript is too short to summarize reliably.")
    chunks = _split_chunks(cleaned)
    chunk_summaries = []
    errors = []
    for chunk in chunks:
        if len(chunk.split()) < 18:
            chunk_summaries.append(chunk)
            continue
        summary = None
        for attempt in range(2):
            try:
                summary = _run_model(chunk, language_code, max_words)
                if summary:
                    break
            except Exception as exc:
                errors.append(str(exc)[:180])
                time.sleep(0.6 * (attempt + 1))
        if not summary:
            # A failed model chunk is not silently passed through as its summary.
            try:
                summary = _ranked_extractive(chunk, max(35, max_words // max(1, len(chunks))))
            except Exception:
                continue
        chunk_summaries.append(summary)

    if not chunk_summaries:
        raise RuntimeError("AI summarization failed for this transcript. Retry the briefing; the transcript is retained in the server cache.")
    combined = " ".join(chunk_summaries)
    if len(combined.split()) > max_words * 1.5:
        try:
            combined = _run_model(combined, language_code, max_words)
        except Exception:
            combined = _ranked_extractive(combined, max_words)
    combined = _normalise_transcript(combined)
    if not _validate_summary(combined, cleaned, language_code, max_words):
        # Conservative source-sentence fallback; never return the raw transcript.
        combined = _ranked_extractive(cleaned, max_words)
    if not _validate_summary(combined, cleaned, language_code, max_words):
        raise RuntimeError("A concise, language-consistent summary could not be validated. The transcript is available; please retry summarization.")
    return combined, cleaned


def _cache_path(cache_key: str) -> Path:
    return CACHE_DIR / (hashlib.sha256(cache_key.encode("utf-8")).hexdigest() + ".json")


def _load_transcript(cache_key: str):
    path = _cache_path(cache_key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_transcript(cache_key: str, transcript: str, whisper_code, whisper_probability, language_code: str):
    path = _cache_path(cache_key)
    path.write_text(json.dumps({"transcript": transcript, "whisper_code": whisper_code,
                                "whisper_probability": whisper_probability,
                                "language_code": language_code}, ensure_ascii=False), encoding="utf-8")


def process_video(source: str, model_size: str = "tiny", max_words: int = 90):
    is_url = source.startswith(("http://", "https://"))
    cache_key = source
    cached = _load_transcript(cache_key)
    if cached:
        transcript = cached["transcript"]
        language_code = cached["language_code"]
    else:
        if is_url:
            with tempfile.TemporaryDirectory(prefix="shortsbrief_") as tmp:
                media = _download_link(source, Path(tmp))
                raw, whisper_code, whisper_probability = _transcribe(media, model_size)
        else:
            media = Path(source)
            if not media.exists():
                raise FileNotFoundError(f"File not found: {source}")
            raw, whisper_code, whisper_probability = _transcribe(media, model_size)
        transcript = _normalise_transcript(raw)
        language_code, detection_method = _detect_language(transcript, whisper_code, whisper_probability)
        _save_transcript(cache_key, transcript, whisper_code, whisper_probability, language_code)

    summary, transcript = summarize_transcript(transcript, language_code, max_words)
    sentences = [s.strip() for s in SENTENCE_SPLIT.split(transcript) if len(s.split()) >= 5]
    return {
        "source": source,
        "title": Path(source).name if not is_url else source,
        "transcript": transcript,
        "summary": summary,
        "key_points": sentences[:4],
        "language_code": language_code,
        "error": "",
    }
