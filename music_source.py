import json
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Track:
    video_id: str
    title: str
    artist: str
    duration: int | None
    thumbnail: str | None = None
    credited_artist: str | None = None

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"

    @property
    def fallback_thumbnail(self) -> str:
        return f"https://i.ytimg.com/vi/{self.video_id}/hqdefault.jpg"


def search_thumbnail(item: dict) -> str | None:
    for thumbnail in reversed(item.get("thumbnails") or []):
        url = thumbnail.get("url")
        if isinstance(url, str) and url.startswith("https://i.ytimg.com/"):
            return url
    return None


def parse_search(output: bytes) -> list[Track]:
    tracks = {}
    for line in output.decode("utf-8").splitlines():
        item = json.loads(line)
        video_id = item.get("id")
        if not isinstance(video_id, str) or not re.fullmatch(r"[\w-]{11}", video_id, re.ASCII):
            continue
        duration = item.get("duration")
        tracks[video_id] = Track(
            video_id,
            item.get("title") or video_id,
            item.get("artist") or item.get("channel") or item.get("uploader") or "",
            int(duration) if isinstance(duration, (int, float)) else None,
            search_thumbnail(item),
            item.get("artist"),
        )
    return list(tracks.values())


def yt_dlp_command() -> list[str]:
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    command = [str(python), "-X", "utf8", "-m", "yt_dlp", "--ignore-config",
               "--no-color", "--socket-timeout", "15"]
    if shutil.which("node"):
        command += ["--js-runtimes", "node"]
    return command


def search_command(query: str) -> list[str]:
    return yt_dlp_command() + ["--flat-playlist", "--dump-json", "--skip-download",
                               "--", f"ytsearch20:{query}"]


def download_command(track: Track, *, cover_only=False) -> list[str]:
    command = yt_dlp_command() + ["--no-playlist", "--write-thumbnail",
                                  "--output", "thumbnail:cover.%(ext)s"]
    if cover_only:
        return command + ["--skip-download", "--", track.url]
    return command + ["--format", "bestaudio", "--progress",
        "--newline", "--progress-template", "download:MP_PROGRESS:%(progress._percent_str)s",
        "--output", "source.%(ext)s", "--", track.url,
    ]


def convert_command(ffmpeg: str, source: Path, target: Path, track: Track,
                    *, cover: Path | None = None, copy_audio=False) -> list[str]:
    command = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-n", "-i", str(source)]
    if cover is not None:
        command += ["-i", str(cover)]
    command += ["-map", "0:a:0", "-id3v2_version", "3"]
    if cover is not None:
        command += ["-map", "1:v:0", "-c:v", "mjpeg", "-disposition:v:0", "attached_pic",
                    "-metadata:s:v:0", "title=Album cover", "-metadata:s:v:0", "comment=Cover (front)"]
    if copy_audio:
        command += ["-c:a", "copy", "-map_metadata", "0"]
    else:
        command += ["-c:a", "libmp3lame", "-q:a", "2", "-metadata", f"title={track.title}",
                    "-metadata", f"artist={track.artist}"]
    return command + [str(target)]


def output_path(folder: Path, track: Track) -> Path:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", track.title).strip(" .")
    # Keep long Unicode titles under the Windows filename component limit.
    stem = stem.encode("utf-16-le")[:240].decode("utf-16-le", errors="ignore").rstrip(" .")
    stem = stem or "Track"
    return folder / f"{stem} [{track.video_id}].mp3"


def display_time(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
