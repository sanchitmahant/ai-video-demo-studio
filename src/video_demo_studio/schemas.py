"""Pydantic v2 schemas for programmatic demo video storyboards and verified media output."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class VideoScene(BaseModel):
    badge: str = Field(..., min_length=2, max_length=60)
    title: str = Field(..., min_length=3, max_length=120)
    points: list[str] = Field(default_factory=list, max_length=4)
    spoken_narration: str = Field(..., min_length=8, max_length=600)
    screenshot_path: str | None = None
    accent: Literal["emerald", "sky", "amber", "rose"] = "emerald"


class VideoStoryboard(BaseModel):
    slug: str = Field(..., pattern=r"^[a-z0-9_-]{3,64}$")
    project_name: str = Field(..., min_length=3, max_length=120)
    voice: str = "en-GB-RyanNeural"
    voice_rate: str = "+6%"
    aspect: Literal["16:9", "9:16"] = "16:9"
    scenes: list[VideoScene] = Field(..., min_length=1, max_length=12)


class VideoRenderResult(BaseModel):
    ok: bool
    slug: str
    mp4_path: str
    poster_path: str
    ass_path: str
    width: int
    height: int
    duration_seconds: float
    file_size_bytes: int
    has_video_stream: bool
    has_audio_stream: bool
