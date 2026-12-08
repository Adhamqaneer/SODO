import re
import stat
import unicodedata
from functools import lru_cache
from pathlib import Path

from mutagen import File, MutagenError
from mutagen.id3 import ID3

from music_source import Track


AUDIO_EXTENSIONS = (".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus", ".wma")
VIDEO_SUFFIX = re.compile(r" \[([A-Za-z0-9_-]{11})\]$")
ARTIST_SEPARATOR = re.compile(r"\s+[-–—]\s+")
TITLE_LABEL = (r"(?:official\s+(?:music\s+)?(?:video|audio)|(?:video\s+)?lyrics|lyrics?\s+video"
               r"|testo\s*[/_]\s*lyrics|كلمات|الفيديو الرسمي)")
TITLE_DECORATION = re.compile(rf"\s*(?:\(\s*{TITLE_LABEL}\s*\)|\[\s*{TITLE_LABEL}\s*\]|\s+[-–—|]\s+{TITLE_LABEL})\s*$", re.I)
ARTIST_DECORATION = re.compile(r"(?:\s+[-–—]\s+topic|vevo|\s+official)$", re.I)


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold()).translate(str.maketrans("ىـ", "ي "))
    characters = (char if char.isalnum() else " " for char in text if not unicodedata.combining(char))
    return " ".join("".join(characters).split())


def song_name(title: str, artist: str = "") -> tuple[str, str]:
    title = VIDEO_SUFFIX.sub("", title).strip()
    while decoration := TITLE_DECORATION.search(title):
        title = title[:decoration.start()].rstrip()
    parts = ARTIST_SEPARATOR.split(title, maxsplit=1)
    if len(parts) == 2:
        artist, title = parts
    return normalized(title), normalized(ARTIST_DECORATION.sub("", artist))


@lru_cache(maxsize=8192)
def file_tags(path: Path, _mtime: int, _size: int) -> tuple[str, str]:
    try:
        audio = File(path, easy=True)
        tags = audio.tags if audio is not None else None
        if isinstance(tags, ID3):
            title = tags.get("TIT2")
            artist = tags.get("TPE1")
            return str(title) if title else "", str(artist) if artist else ""
        if tags:
            title = tags.get("title") or tags.get("Title") or [""]
            artist = tags.get("artist") or tags.get("Author") or [""]
            return str(title[0]), str(artist[0])
    except (OSError, MutagenError, ValueError):
        pass
    return "", ""


def find_duplicate(track: Track, paths: list[Path], interrupted=lambda: False) -> Path | None:
    expected_title, expected_artist = song_name(track.title, track.credited_artist or "")
    possible = None
    for path in paths:
        if interrupted():
            return None
        try:
            info = path.stat()
        except OSError:
            continue
        if not stat.S_ISREG(info.st_mode):
            continue

        saved_id = VIDEO_SUFFIX.search(path.stem)
        if saved_id and saved_id[1] == track.video_id:
            return path
        if not expected_title or possible is not None:
            continue

        title, artist = file_tags(path, info.st_mtime_ns, info.st_size)
        if not title:
            title = path.stem
        candidate_title, candidate_artist = song_name(title, artist)
        if candidate_title == expected_title and (
            not candidate_artist or not expected_artist or candidate_artist == expected_artist
        ):
            possible = path
    return possible
