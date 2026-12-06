# AI Video Demo & Narration Studio

**Live Interactive Studio:** https://ai-video-demo-studio.vercel.app/

![AI Video Demo Studio Live Demo](./assets/demo.gif)

Programmatic Python/FFmpeg video authoring pipeline generating narrated engineering walkthroughs (**16:9 landscape MP4s** and **9:16 vertical clips**) from declarative **Pydantic v2** storyboards, live UI screenshots, Microsoft Edge Neural TTS `WordBoundary` synchronized **ASS karaoke subtitles**, ambient chord synthesis, and **FFprobe** fail-closed media validation.

## Architecture

```mermaid
flowchart LR
    SB[Pydantic VideoStoryboard] --> TTS[Edge Neural TTS / Audio Bed<br/>WordBoundary ms Timings]
    SB --> PIL[Pillow Compositor<br/>Architecture + Live Screenshots]
    TTS --> ASS[ASS Word-Highlight Subtitles]
    PIL --> FFM[FFmpeg H.264 + AAC<br/>Progress Bar &amp; Audio Mix]
    ASS --> FFM
    FFM --> PRB[FFprobe Verification Gate<br/>Video + Audio Streams]
```

## Quick Start

```bash
pip install -e ".[dev]"
pytest -v
uvicorn video_demo_studio.api:app --reload --port 8000
python -m video_demo_studio.mcp_server
```
