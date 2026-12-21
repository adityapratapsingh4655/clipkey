import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from clipkey.config import MAX_CLIP_DURATION_SEC


def get_ffmpeg_path() -> str:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise RuntimeError("FFmpeg executable not found.")


@dataclass
class MediaProbe:
    duration_sec: float
    has_audio: bool
    width: int
    height: int


@dataclass
class UrlInspectResult:
    title: str
    duration_sec: float
    webpage_url: str
    platform: str
    thumbnail_url: Optional[str]


def validate_trim_window(start_sec: float, end_sec: float) -> float:
    if start_sec < 0:
        raise ValueError("Start time cannot be negative.")
    duration = round(end_sec - start_sec, 3)
    if duration <= 0:
        raise ValueError("End time must be greater than start time.")
    if duration > MAX_CLIP_DURATION_SEC:
        raise ValueError(f"Clip duration cannot exceed {MAX_CLIP_DURATION_SEC:.0f} seconds.")
    return duration


def probe_media(input_path: Path) -> MediaProbe:
    """Probe duration and audio stream using ffmpeg stderr output (no ffprobe dependency required)."""
    ffmpeg = get_ffmpeg_path()
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        [ffmpeg, "-i", str(input_path)],
        capture_output=True,
        text=True,
        creationflags=creationflags,
    )
    info = proc.stderr or ""
    duration_sec = 0.0
    has_audio = "Audio:" in info
    width, height = 0, 0
    for line in info.splitlines():
        line = line.strip()
        if line.startswith("Duration:"):
            raw = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
            parts = raw.split(":")
            if len(parts) == 3:
                try:
                    duration_sec = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
                except ValueError:
                    pass
        if "Video:" in line and width == 0:
            for token in line.replace(",", " ").split():
                if "x" in token and token.replace("x", "").isdigit():
                    w_s, h_s = token.split("x", 1)
                    width, height = int(w_s), int(h_s)
                    break
    return MediaProbe(duration_sec=duration_sec, has_audio=has_audio, width=width, height=height)


def trim_video_to_mp4(
    input_path: Path,
    start_sec: float,
    end_sec: float,
    output_mp4: Path,
    output_thumb: Path,
) -> MediaProbe:
    duration = validate_trim_window(start_sec, end_sec)
    ffmpeg = get_ffmpeg_path()
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    cmd = [
        ffmpeg,
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-i",
        str(input_path),
        "-t",
        f"{duration:.3f}",
        "-vf",
        "scale='min(720,iw)':-2:flags=lanczos",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "24",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        str(output_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, creationflags=creationflags)
    if res.returncode != 0 or not output_mp4.exists():
        raise RuntimeError(f"FFmpeg trim failed: {res.stderr[-400:]}")

    thumb_cmd = [
        ffmpeg,
        "-y",
        "-ss",
        "0.2",
        "-i",
        str(output_mp4),
        "-vframes",
        "1",
        "-vf",
        "scale='min(320,iw)':-2",
        str(output_thumb),
    ]
    subprocess.run(thumb_cmd, capture_output=True, text=True, creationflags=creationflags)
    return probe_media(output_mp4)


def make_image_thumbnail(input_path: Path, output_thumb: Path) -> None:
    from PIL import Image

    with Image.open(input_path) as img:
        img = img.convert("RGB")
        img.thumbnail((320, 320))
        img.save(output_thumb, format="JPEG", quality=85)


def inspect_media_url(url: str) -> UrlInspectResult:
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    lower = url.lower()
    platform = "instagram" if "instagram.com" in lower else "youtube" if ("youtube.com" in lower or "youtu.be" in lower) else "upload"
    return UrlInspectResult(
        title=str(info.get("title") or "Imported Clip")[:80],
        duration_sec=float(info.get("duration") or 0.0),
        webpage_url=str(info.get("webpage_url") or url),
        platform=platform,
        thumbnail_url=info.get("thumbnail"),
    )


def download_url_for_trimming(url: str, target_dir: Path) -> Path:
    import yt_dlp

    ffmpeg = get_ffmpeg_path()
    out_tmpl = str(target_dir / "source.%(ext)s")
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best",
        "merge_output_format": "mp4",
        "ffmpeg_location": str(Path(ffmpeg).parent),
        "outtmpl": out_tmpl,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = Path(ydl.prepare_filename(info))
        mp4_candidate = filename.with_suffix(".mp4")
        if mp4_candidate.exists():
            return mp4_candidate
        if filename.exists():
            return filename
    raise RuntimeError("Failed to download video from URL.")
