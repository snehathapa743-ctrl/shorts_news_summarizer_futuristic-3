# visit

https://shorts-news-summarizer-futuristic-3.netlify.app/

# News Summarisation Using Shorts

A responsive public-facing website powered by the existing Python AI pipeline. It accepts supported video URLs or uploaded audio/video files, transcribes speech, summarizes the content, extracts key takeaways, and lets visitors download a text briefing. The UI is built with HTML, CSS, and JavaScript; FastAPI serves the frontend and API.

## Features

- Futuristic, responsive news-tech interface with hover motion, subtle animation, scroll reveals, and reduced-motion support.
- Paste up to 10 video URLs at once (one per line); each link gets an independent result card and a failed link does not stop the rest of the batch.
- Drag-and-drop/file upload for one local audio/video file (200 MB application limit).
- Automatic speech-language detection using Faster-Whisper.
- No manual output-language selector: summaries stay in the detected audio language. English uses DistilBART and Hindi uses a multilingual XLSum model. Other detected languages use extractive sentence selection so the output stays in the source language.
- Summary, key takeaways, expandable transcript, copy summary, and TXT download.
- Guest mode with no account requirement. Up to 18 recent results are saved in browser local storage on the same device.
- Cached speech and English summarization models for faster subsequent requests.
- Clear error states and health endpoint at `/api/health`.

## Run on macOS / Linux

Python 3.12 is recommended (Python 3.9 is not supported by current yt-dlp releases). From the extracted project folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:8000** in your browser.

For media compatibility, install FFmpeg if it is not already available. On macOS with Homebrew:

```bash
brew install ffmpeg
```

The first run may take time because speech and summarization models need to be downloaded. Processing runs on the machine hosting this application and can be CPU-intensive.

## Notes before public deployment

- This is a functional project prototype, not a fully hardened multi-tenant service. Before exposing it publicly, add authentication/rate limiting if needed, background jobs and timeouts for long media, stricter URL/domain and network-access validation, deployment-level upload limits, and operational monitoring.
- Guest history is browser-local, not synced across devices or users. Sign-in is intentionally not implemented as a fake/demo feature; visitors can use the app without an account.
- Some video platforms block automated downloads or require login. Upload only content you have permission to process.
- English uses `sshleifer/distilbart-cnn-12-6`; Hindi uses `csebuetnlp/mT5_multilingual_XLSum`. If a language-specific model fails to load, the app falls back to selecting transcript sentences to preserve the spoken language. Other languages currently use this extractive fallback.
- The app summarizes spoken audio. OCR of on-screen text, visual scene understanding, and rendering a new video Short are not included.
- The tool does not independently verify whether news claims are true.


## Multiple links and language-aware summaries

- Paste up to 10 supported video URLs in the Video Links box, one URL per line. The app processes each independently and displays a separate result card for each successful video. A failed link does not stop the rest of the batch.
- Speech language is detected by Faster-Whisper. English transcripts use DistilBART; Hindi transcripts use the multilingual XLSum model. For other detected languages, the app selects sentences from the original transcript to avoid translating the summary into English.
- On Python 3.12, use the project virtual environment and install dependencies with `python -m pip install -r requirements.txt`. The `av<19` pin avoids the `metadata_errors` incompatibility seen with newer PyAV releases.


## Backend reliability updates

- The frontend files (`web/index.html`, `web/assets/style.css`, `web/assets/app.js`) are unchanged.
- Transcripts are normalized, deduplicated, retained separately from generated summaries, and cached on disk.
- Retrying the same public URL reuses its transcript instead of downloading/transcribing again. Re-uploading the same media file reuses its transcript based on a content hash.
- Hindi/English detection combines script analysis, `langdetect`, and the Whisper language result as a fallback. It does not silently default to English.
- Long transcripts are sentence-chunked and summarized chunk by chunk. Model calls are retried; conservative source-sentence extraction is used only as a fallback and is validated to be shorter than the transcript.
- If a reliable summary cannot be produced, the API returns an explicit error instead of presenting the transcript as a summary.
- Transcript cache files are stored under `.cache/transcripts/`; do not share this folder publicly if source transcripts are private.
