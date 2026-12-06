"""Tests for ASS karaoke compilation, ambient WAV synthesis, FFmpeg MP4 render & FastAPI."""
from __future__ import annotations

import wave
from pathlib import Path

from fastapi.testclient import TestClient

from video_demo_studio import api as api_mod
from video_demo_studio.engine import (
    WordTiming,
    build_karaoke_ass_file,
    generate_ambient_pad_wav,
    render_storyboard_video,
)
from video_demo_studio.schemas import VideoScene, VideoStoryboard


def test_ass_subtitle_and_ambient_pad_generation(tmp_path: Path) -> None:
    timings = [
        WordTiming("Hybrid", 0.0, 0.3, 0),
        WordTiming("RAG", 0.32, 0.65, 0),
        WordTiming("Demo", 0.70, 1.0, 1),
    ]
    ass_path = build_karaoke_ass_file(timings, tmp_path / "demo.ass", width=1280, height=720)
    txt = ass_path.read_text(encoding="utf-8")
    assert "PlayResX: 1280" in txt
    assert txt.count("Dialogue:") == 3

    wav_path = generate_ambient_pad_wav(1.5, tmp_path / "bed.wav")
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 44100


def test_render_offline_mp4_passes_ffprobe_verification(tmp_path: Path) -> None:
    sb = VideoStoryboard(
        slug="unit_demo",
        project_name="Unit Verification Demo",
        aspect="16:9",
        scenes=[
            VideoScene(
                badge="TEST SCENE",
                title="Deterministic Video Pipeline",
                points=["FFmpeg H.264 + AAC", "ASS synced subtitles"],
                spoken_narration="Deterministic offline test rendering valid video and stereo audio streams.",
            )
        ],
    )
    res = render_storyboard_video(sb, tmp_path, offline_silent_tts=True)
    assert res.ok is True
    assert res.has_video_stream is True
    assert res.has_audio_stream is True
    assert res.width == 1280
    assert res.height == 720
    assert res.duration_seconds >= 1.2
    assert res.file_size_bytes > 5000


def test_fastapi_storyboard_validation_endpoint() -> None:
    client = TestClient(api_mod.app)
    assert client.get("/").status_code == 200
    assert client.get("/health").json()["ok"] is True

    r = client.post("/v1/storyboard/validate", json=api_mod.sample_storyboard().model_dump())
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["resolution"] == "1280x720"
