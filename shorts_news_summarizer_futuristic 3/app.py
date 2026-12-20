from pathlib import Path
import tempfile
import os

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl, Field

from src.pipeline import process_video

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".mp3", ".wav", ".m4a", ".aac", ".ogg"}

app = FastAPI(title="News Summarisation Using Shorts API", version="2.1.0")
app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")


class LinkRequest(BaseModel):
    url: HttpUrl
    model_size: str = "tiny"
    max_words: int = 90


class LinksRequest(BaseModel):
    urls: list[HttpUrl] = Field(min_length=1, max_length=10)
    model_size: str = "tiny"
    max_words: int = 90


def _validate_options(model_size: str, max_words: int):
    if model_size not in {"tiny", "base", "small"}:
        raise HTTPException(status_code=400, detail="Choose a valid speech recognition model size.")
    if not 40 <= max_words <= 180:
        raise HTTPException(status_code=400, detail="Summary length must be between 40 and 180 words.")


@app.get("/")
def home():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "News Summarisation Using Shorts"}


@app.post("/api/summarize-link")
def summarize_link(request: LinkRequest):
    _validate_options(request.model_size, request.max_words)
    try:
        return process_video(str(request.url), model_size=request.model_size, max_words=request.max_words)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)[:900]) from exc


@app.post("/api/summarize-links")
def summarize_links(request: LinksRequest):
    """Process up to ten links independently so one bad URL does not stop the batch."""
    _validate_options(request.model_size, request.max_words)
    results = []
    for url in request.urls:
        source = str(url)
        try:
            result = process_video(source, model_size=request.model_size, max_words=request.max_words)
            result["ok"] = True
        except Exception as exc:
            result = {"source": source, "title": source, "error": str(exc)[:500], "ok": False}
        results.append(result)
    return {"results": results, "total": len(results), "succeeded": sum(1 for item in results if item.get("ok"))}


@app.post("/api/summarize-upload")
def summarize_upload(
    file: UploadFile = File(...),
    model_size: str = Form("tiny"),
    max_words: int = Form(90),
):
    _validate_options(model_size, max_words)
    filename = Path(file.filename or "upload").name
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type. Upload a video or audio file such as MP4, MOV, MP3 or WAV.")
    try:
        with tempfile.TemporaryDirectory(prefix="shortsbrief_upload_") as tmp:
            target = Path(tmp) / filename
            size = 0
            with target.open("wb") as output:
                while True:
                    chunk = file.file.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(status_code=413, detail="File is larger than the 200 MB upload limit.")
                    output.write(chunk)
            result = process_video(str(target), model_size=model_size, max_words=max_words)
            result["title"] = filename
            result["source"] = filename
            return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)[:900]) from exc
    finally:
        try:
            file.file.close()
        except Exception:
            pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), reload=False)
