import asyncio
import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse

from app.core.config import get_settings


def validate_public_url(raw_url: str) -> None:
    parsed = urlparse(raw_url)
    if parsed.scheme not in {"https", "http"} or parsed.username or parsed.password:
        raise ValueError("Only public HTTP(S) video URLs are accepted")
    host = parsed.hostname
    if not host:
        raise ValueError("URL must include a hostname")
    if parsed.port not in {None, 80, 443}:
        raise ValueError("Non-standard URL ports are not allowed")
    if host.lower() not in {"youtube.com", "www.youtube.com", "youtu.be", "m.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}:
        raise ValueError("This source is not supported; upload a video or use an authorized YouTube URL")
    try:
        addresses = socket.getaddrinfo(host, None)
        if any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
            raise ValueError("Private or non-public URL destination rejected")
    except socket.gaierror as exc:
        raise ValueError("Could not resolve video host") from exc


async def run_process(*args: str, timeout: int = 3600) -> str:
    process = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise RuntimeError("Media subprocess timed out")
    if process.returncode:
        raise RuntimeError(stderr.decode(errors="replace")[-4000:])
    return stdout.decode(errors="replace")


def media_dir(video_id: str) -> Path:
    path = Path(get_settings().media_root).resolve() / video_id
    path.mkdir(parents=True, exist_ok=True)
    return path


async def download_youtube(url: str, video_id: str) -> Path:
    validate_public_url(url)
    output = media_dir(video_id) / "source.%(ext)s"
    await run_process("yt-dlp", "--no-playlist", "--max-filesize", str(get_settings().max_upload_bytes), "--match-filter", f"duration <= {get_settings().max_video_seconds}", "-f", "bv*+ba/b", "--merge-output-format", "mp4", "-o", str(output), url)
    candidates = [p for p in media_dir(video_id).glob("source.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
    if not candidates:
        raise RuntimeError("Downloader did not produce a supported video")
    return candidates[0]


async def probe_duration(path: Path) -> float:
    value = await run_process("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path))
    return float(value.strip())


async def extract_audio(video: Path, audio: Path) -> None:
    await run_process("ffmpeg", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio))


async def render_clip(source: Path, target: Path, start: float, end: float, aspect: str, caption_file: Path | None = None) -> None:
    duration = end - start
    vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920" if aspect == "9:16" else ("scale=1080:1080:force_original_aspect_ratio=increase,crop=1080:1080" if aspect == "1:1" else "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080")
    if caption_file:
        escaped_caption = caption_file.as_posix().replace(":", "\\:").replace("'", "\\'")
        vf += f",subtitles='{escaped_caption}'"
    await run_process("ffmpeg", "-y", "-ss", str(start), "-i", str(source), "-t", str(duration), "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(target))


def write_srt(segments: list[dict], start: float, end: float, destination: Path) -> None:
    def ts(value: float) -> str:
        ms = int(value * 1000)
        h, rem = divmod(ms, 3_600_000); m, rem = divmod(rem, 60_000); s, milli = divmod(rem, 1000)
        return f"{h:02}:{m:02}:{s:02},{milli:03}"
    lines = []
    for index, seg in enumerate(segments, 1):
        a, b = max(0, seg["start"] - start), min(end - start, seg["end"] - start)
        if b > a:
            lines += [str(index), f"{ts(a)} --> {ts(b)}", seg["text"], ""]
    destination.write_text("\n".join(lines), encoding="utf-8")
