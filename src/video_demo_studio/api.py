"""FastAPI REST & interactive Web UI for ai-video-demo-studio."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .schemas import VideoScene, VideoStoryboard

WEB_DIR = Path(__file__).resolve().parents[2] / "web"

app = FastAPI(title="AI Video Demo & Narration Studio", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/")
def studio() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/health")
def health() -> dict:
    return {"ok": True, "status": "ONLINE", "engine": "edge-tts + wordboundary-ass + ffmpeg"}


@app.post("/v1/storyboard/validate")
def validate_storyboard(storyboard: VideoStoryboard) -> dict:
    est_words = sum(len(s.spoken_narration.split()) for s in storyboard.scenes)
    return {
        "ok": True,
        "slug": storyboard.slug,
        "scene_count": len(storyboard.scenes),
        "estimated_words": est_words,
        "estimated_duration_s": round(max(2.0, est_words / 2.5), 1),
        "resolution": "1280x720" if storyboard.aspect == "16:9" else "1080x1920",
        "validated": storyboard.model_dump(),
    }


def sample_storyboard() -> VideoStoryboard:
    return VideoStoryboard(
        slug="sample_architecture_demo",
        project_name="Hybrid RAG Walkthrough",
        aspect="16:9",
        scenes=[
            VideoScene(
                badge="SYSTEM OVERVIEW",
                title="Okapi BM25 + 3-Gram Cosine Hybrid RAG",
                points=["RRF (k=60) lexical + semantic fusion", "Fail-closed abstention on unknown queries", "8/8 pytest passing"],
                spoken_narration="This walkthrough shows deterministic Hybrid RAG with Reciprocal Rank Fusion and automated faithfulness guardrails.",
            )
        ],
    )
