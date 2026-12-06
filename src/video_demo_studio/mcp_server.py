"""FastMCP stdio server for storyboard validation and ASS karaoke generation."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:
    from mcp.server.fastmcp import FastMCP

from .engine import WordTiming, build_karaoke_ass_file
from .schemas import VideoStoryboard

mcp = FastMCP("ai-video-demo-studio")


@mcp.tool()
def validate_video_storyboard(storyboard_json: str) -> str:
    """Validate storyboard scenes, narration budgets, and output resolution via Pydantic v2."""
    sb = VideoStoryboard(**json.loads(storyboard_json))
    return json.dumps({"ok": True, "slug": sb.slug, "scenes": len(sb.scenes), "aspect": sb.aspect}, indent=2)


@mcp.tool()
def compile_ass_subtitles(words_json: str, aspect: str = "16:9") -> str:
    """Compile millisecond-timed words into an ASS karaoke subtitle track."""
    items = [WordTiming(**w) for w in json.loads(words_json)]
    w, h = (1280, 720) if aspect == "16:9" else (1080, 1920)
    with tempfile.TemporaryDirectory() as tmp:
        ass_p = build_karaoke_ass_file(items, Path(tmp) / "out.ass", width=w, height=h)
        return ass_p.read_text(encoding="utf-8")


if __name__ == "__main__":
    mcp.run()
