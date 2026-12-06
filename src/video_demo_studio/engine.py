"""Neural TTS, WordBoundary ASS karaoke, screenshot frame compositing & FFmpeg video mastering."""
from __future__ import annotations

import asyncio
import json
import math
import shutil
import struct
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from .schemas import VideoRenderResult, VideoScene, VideoStoryboard

FPS = 24
SAMPLE_RATE = 44100

ACCENT_HEX = {
    "emerald": (16, 185, 129),
    "sky": (56, 189, 248),
    "amber": (245, 158, 11),
    "rose": (244, 63, 94),
}


@dataclass
class WordTiming:
    text: str
    start_s: float
    end_s: float
    scene_idx: int = 0


def _load_font(size: int, mono: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = (
        ["consola.ttf", "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf"]
        if mono
        else ["segoeuib.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"]
    )
    for name in candidates:
        for base in ("C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation"):
            p = Path(base) / name
            if p.exists():
                try:
                    return ImageFont.truetype(str(p), size=size)
                except Exception:
                    pass
    return ImageFont.load_default()


def _format_ass_time(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - math.floor(sec)) * 100.0)) % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_karaoke_ass_file(
    timings: Iterable[WordTiming],
    out_ass: Path,
    *,
    width: int = 1280,
    height: int = 720,
) -> Path:
    """Emit ASS subtitle script with per-word highlighting safely clear of lower chrome."""
    margin_v = 48 if width >= height else 380
    font_size = 30 if width >= height else 46
    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {width}",
            f"PlayResY: {height}",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: DemoSub,Segoe UI,{font_size},&H00F8FAFC,&H0081B910,&H0008090A,&H9008090A,-1,0,0,0,100,100,0,0,3,2,0,2,64,64,{margin_v},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    items = list(timings)
    events: list[str] = []
    idx = 0
    chunk = 7 if width >= height else 5
    while idx < len(items):
        group: list[WordTiming] = []
        cur_scene = items[idx].scene_idx
        while idx < len(items) and len(group) < chunk and items[idx].scene_idx == cur_scene:
            group.append(items[idx])
            idx += 1
        for active_i, active_word in enumerate(group):
            st = active_word.start_s
            en = group[active_i + 1].start_s if active_i + 1 < len(group) else max(st + 0.14, active_word.end_s + 0.06)
            en = max(st + 0.08, en)
            parts: list[str] = []
            for j, w in enumerate(group):
                safe = w.text.replace("{", "(").replace("}", ")").replace("\n", " ").strip()
                if j == active_i:
                    parts.append(r"{\c&H0081B910&}" + safe + r"{\r}")
                else:
                    parts.append(r"{\c&H00F8FAFC&}" + safe)
            events.append(f"Dialogue: 0,{_format_ass_time(st)},{_format_ass_time(en)},DemoSub,,0,0,0,,{' '.join(parts)}")

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "\n" + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass


def generate_ambient_pad_wav(duration_s: float, out_wav: Path, *, sample_rate: int = SAMPLE_RATE) -> Path:
    """Synthesize a gentle stereo harmonic pad bed in pure stdlib Python."""
    total_frames = max(1, int(round(max(0.5, duration_s) * sample_rate)))
    freqs = (146.83, 220.00, 293.66, 369.99)  # soft Dadd9 harmonic pad
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    raw = bytearray()
    fade_len = min(total_frames // 3, int(0.6 * sample_rate))
    for i in range(total_frames):
        t = i / sample_rate
        env = 1.0
        if i < fade_len:
            env = i / max(1, fade_len)
        elif i > total_frames - fade_len:
            env = (total_frames - i) / max(1, fade_len)
        lfo = 0.72 + 0.28 * math.sin(2.0 * math.pi * 0.22 * t)
        val_l = sum(math.sin(2.0 * math.pi * f * t + idx * 0.3) for idx, f in enumerate(freqs)) / len(freqs)
        val_r = sum(math.sin(2.0 * math.pi * (f * 1.002) * t + idx * 0.6) for idx, f in enumerate(freqs)) / len(freqs)
        s_l = max(-32767, min(32767, int(val_l * env * lfo * 1800)))
        s_r = max(-32767, min(32767, int(val_r * env * lfo * 1800)))
        raw.extend(struct.pack("<hh", s_l, s_r))

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(raw))
    return out_wav


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if draw.textlength(cand, font=font) <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_scene_frame(
    storyboard: VideoStoryboard,
    scene: VideoScene,
    scene_idx: int,
    total_scenes: int,
    out_png: Path,
) -> Path:
    """Render crisp 1280x720 (or 1080x1920) slide compositing optional live UI screenshot."""
    w, h = (1280, 720) if storyboard.aspect == "16:9" else (1080, 1920)
    accent = ACCENT_HEX.get(scene.accent, (16, 185, 129))
    img = Image.new("RGB", (w, h), (8, 9, 10))
    draw = ImageDraw.Draw(img)

    # Subtle architectural grid
    step = 48
    for x in range(0, w, step):
        draw.line([(x, 0), (x, h)], fill=(20, 23, 29), width=1)
    for y in range(0, h, step):
        draw.line([(0, y), (w, y)], fill=(20, 23, 29), width=1)

    f_mono = _load_font(18 if w >= h else 24, mono=True)
    f_h1 = _load_font(34 if w >= h else 44)
    f_body = _load_font(21 if w >= h else 28)

    # Header bar
    draw.rectangle([(0, 0), (w, 58)], fill=(14, 16, 20))
    draw.line([(0, 58), (w, 58)], fill=(45, 52, 66), width=2)
    draw.ellipse([(26, 21), (42, 37)], fill=accent)
    draw.text((54, 18), f"SANCHIT KAUSHAL  //  {storyboard.project_name.upper()}", fill=(247, 248, 248), font=f_mono)
    scene_tag = f"SCENE {scene_idx + 1}/{total_scenes} · {scene.badge.upper()}"
    tw = draw.textlength(scene_tag, font=f_mono)
    draw.text((w - tw - 26, 18), scene_tag, fill=accent, font=f_mono)

    has_shot = bool(scene.screenshot_path and Path(scene.screenshot_path).is_file())
    if w >= h and has_shot:
        # Left info column + Right crisp framed app screenshot
        col_w = 500
        y_cur = 96
        draw.rounded_rectangle([(34, y_cur), (34 + 340, y_cur + 32)], radius=6, fill=(20, 26, 34), outline=accent, width=2)
        draw.text((48, y_cur + 6), scene.badge.upper(), fill=accent, font=f_mono)
        y_cur += 52
        for ln in _wrap_text(draw, scene.title, f_h1, col_w - 30):
            draw.text((34, y_cur), ln, fill=(247, 248, 248), font=f_h1)
            y_cur += 44
        y_cur += 16
        for pt in scene.points[:4]:
            draw.ellipse([(38, y_cur + 10), (48, y_cur + 20)], fill=accent)
            for p_ln in _wrap_text(draw, pt, f_body, col_w - 50):
                draw.text((62, y_cur), p_ln, fill=(190, 198, 210), font=f_body)
                y_cur += 30
            y_cur += 10

        shot = Image.open(scene.screenshot_path).convert("RGB")
        box_x, box_y, box_w, box_h = 560, 88, 690, 505
        draw.rounded_rectangle([(box_x - 4, box_y - 4), (box_x + box_w + 4, box_y + box_h + 4)], radius=12, fill=(14, 16, 20), outline=(65, 75, 92), width=2)
        shot.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
        px = box_x + (box_w - shot.width) // 2
        py = box_y + (box_h - shot.height) // 2
        img.paste(shot, (px, py))
    else:
        y_cur = 110 if w >= h else 160
        max_tw = w - 120
        draw.rounded_rectangle([(56, y_cur), (56 + 420, y_cur + 36)], radius=6, fill=(20, 26, 34), outline=accent, width=2)
        draw.text((74, y_cur + 8), scene.badge.upper(), fill=accent, font=f_mono)
        y_cur += 64
        for ln in _wrap_text(draw, scene.title, f_h1, max_tw):
            draw.text((56, y_cur), ln, fill=(247, 248, 248), font=f_h1)
            y_cur += 48
        y_cur += 22
        for pt in scene.points[:4]:
            draw.rounded_rectangle([(56, y_cur), (w - 56, y_cur + 64)], radius=10, fill=(18, 22, 29), outline=(42, 48, 60), width=1)
            draw.ellipse([(76, y_cur + 25), (90, y_cur + 39)], fill=accent)
            draw.text((108, y_cur + 20), pt[:82], fill=(224, 230, 238), font=f_body)
            y_cur += 82

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_png), format="PNG")
    return out_png


async def _synth_edge_tts(text: str, voice: str, rate: str, dest_mp3: Path) -> Tuple[List[dict], bool]:
    import edge_tts

    comm = edge_tts.Communicate(text, voice=voice, rate=rate, boundary="WordBoundary")
    boundaries: list[dict] = []
    audio_chunks: list[bytes] = []
    async for chunk in comm.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            audio_chunks.append(chunk["data"])
        elif ctype == "WordBoundary":
            boundaries.append(
                {
                    "text": str(chunk.get("text") or ""),
                    "offset_s": float(chunk.get("offset", 0)) / 10_000_000.0,
                    "duration_s": max(0.08, float(chunk.get("duration", 1_500_000)) / 10_000_000.0),
                }
            )
    dest_mp3.write_bytes(b"".join(audio_chunks))
    return boundaries, True


def _probe_media(path: Path) -> dict:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout or "{}")


def verify_rendered_video(mp4_path: Path) -> dict:
    """Fail-closed inspection of rendered MP4 dimensions, duration, video codec, and audio stream."""
    info = _probe_media(mp4_path)
    streams = info.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float((info.get("format") or {}).get("duration") or 0.0)
    return {
        "has_video": v_stream is not None,
        "has_audio": a_stream is not None,
        "width": int(v_stream.get("width") or 0) if v_stream else 0,
        "height": int(v_stream.get("height") or 0) if v_stream else 0,
        "duration_s": round(dur, 2),
        "size_bytes": mp4_path.stat().st_size if mp4_path.exists() else 0,
    }


def render_storyboard_video(
    storyboard: VideoStoryboard,
    out_dir: Path,
    *,
    offline_silent_tts: bool = False,
) -> VideoRenderResult:
    """Render an MP4 + poster JPG + ASS subtitle track from a Pydantic VideoStoryboard."""
    target_dir = out_dir / storyboard.slug
    work_dir = target_dir / "_work"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    target_dir.mkdir(parents=True, exist_ok=True)

    width, height = (1280, 720) if storyboard.aspect == "16:9" else (1080, 1920)
    word_timings: list[WordTiming] = []
    scene_clips: list[Path] = []
    scene_wavs: list[Path] = []
    cumulative_s = 0.0

    for idx, scene in enumerate(storyboard.scenes):
        wav_path = work_dir / f"scene_{idx:02d}.wav"
        png_path = work_dir / f"frame_{idx:02d}.png"
        clip_path = work_dir / f"clip_{idx:02d}.mp4"

        if offline_silent_tts:
            tokens = [t for t in scene.spoken_narration.split() if t]
            dur_s = max(1.6, len(tokens) * 0.24)
            generate_ambient_pad_wav(dur_s, wav_path)
            step = (dur_s - 0.2) / max(1, len(tokens))
            for k, tok in enumerate(tokens):
                word_timings.append(WordTiming(tok, cumulative_s + k * step, cumulative_s + (k + 1) * step, idx))
        else:
            raw_mp3 = work_dir / f"scene_{idx:02d}.mp3"
            boundaries, _ = asyncio.run(_synth_edge_tts(scene.spoken_narration, storyboard.voice, storyboard.voice_rate, raw_mp3))
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(raw_mp3), "-af", "apad=pad_dur=0.25", "-ar", str(SAMPLE_RATE), "-ac", "2", str(wav_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            media_info = _probe_media(wav_path)
            dur_s = max(1.2, float((media_info.get("format") or {}).get("duration") or 2.0))
            if boundaries:
                for b in boundaries:
                    word_timings.append(WordTiming(b["text"], cumulative_s + b["offset_s"], cumulative_s + b["offset_s"] + b["duration_s"], idx))
            else:
                tokens = [t for t in scene.spoken_narration.split() if t]
                step = (dur_s - 0.25) / max(1, len(tokens))
                for k, tok in enumerate(tokens):
                    word_timings.append(WordTiming(tok, cumulative_s + k * step, cumulative_s + (k + 1) * step, idx))

        render_scene_frame(storyboard, scene, idx, len(storyboard.scenes), png_path)
        subprocess.run(
            [
                "ffmpeg", "-y", "-loop", "1", "-framerate", str(FPS), "-i", str(png_path),
                "-t", f"{dur_s:.3f}", "-vf", f"scale={width}:{height},fps={FPS},format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", str(clip_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        scene_clips.append(clip_path)
        scene_wavs.append(wav_path)
        cumulative_s += dur_s

    v_list = work_dir / "vlist.txt"
    v_list.write_text("\n".join(f"file '{p.name}'" for p in scene_clips), encoding="utf-8")
    v_concat = work_dir / "visual.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", v_list.name, "-c", "copy", v_concat.name], cwd=str(work_dir), capture_output=True, check=True)

    a_list = work_dir / "alist.txt"
    a_list.write_text("\n".join(f"file '{p.name}'" for p in scene_wavs), encoding="utf-8")
    a_concat = work_dir / "voice.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", a_list.name, "-c", "copy", a_concat.name], cwd=str(work_dir), capture_output=True, check=True)

    bed_wav = work_dir / "bed.wav"
    generate_ambient_pad_wav(cumulative_s, bed_wav)

    ass_out = target_dir / f"{storyboard.slug}.ass"
    build_karaoke_ass_file(word_timings, ass_out, width=width, height=height)
    local_ass = work_dir / "subs.ass"
    shutil.copy2(ass_out, local_ass)

    mp4_out = out_dir / f"{storyboard.slug}.mp4"
    poster_out = out_dir / f"{storyboard.slug}.jpg"
    dur_safe = max(1.0, cumulative_s)
    fc = (
        f"[0:v]drawbox=x=0:y=56:w='iw*min(1,t/{dur_safe:.3f})':h=4:color=0x10B981@0.95:t=fill,"
        f"ass='{local_ass.name}'[vout];"
        f"[1:a]volume=1.05[v1];[2:a]volume=0.14[v2];"
        f"[v1][v2]amix=inputs=2:duration=first:normalize=0[aout]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", v_concat.name, "-i", a_concat.name, "-i", bed_wav.name,
            "-filter_complex", fc, "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "24", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "128k", "-ar", str(SAMPLE_RATE), "-movflags", "+faststart", "-shortest",
            str(mp4_out),
        ],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        check=True,
    )
    subprocess.run(["ffmpeg", "-y", "-ss", "0.8", "-i", str(mp4_out), "-frames:v", "1", "-q:v", "3", str(poster_out)], capture_output=True, check=True)
    shutil.rmtree(work_dir, ignore_errors=True)

    meta = verify_rendered_video(mp4_out)
    return VideoRenderResult(
        ok=bool(meta["has_video"] and meta["has_audio"] and meta["duration_s"] > 0.5),
        slug=storyboard.slug,
        mp4_path=str(mp4_out),
        poster_path=str(poster_out),
        ass_path=str(ass_out),
        width=meta["width"],
        height=meta["height"],
        duration_seconds=meta["duration_s"],
        file_size_bytes=meta["size_bytes"],
        has_video_stream=meta["has_video"],
        has_audio_stream=meta["has_audio"],
    )
