# SODO

SODO is a Windows app for finding songs on YouTube, playing them inside the app, and downloading them as MP3 files. You can save downloads to a local folder or a USB drive. SODO remembers the last folder you used.

## Getting started

Install Python 3.11 or later and put FFmpeg and either Deno or Node.js on your PATH. Open PowerShell in the project folder and run:

```powershell
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe .\app.py
```

After setup, you can also open `Launch MusicDesk.cmd` to start the app.

## Features

- Search in Arabic or English. Results show artwork, the channel, and the duration when available.
- Play YouTube videos in the app or download MP3 files using the buttons beside each result.
- Download one track at a time, with progress and cancellation. SODO embeds the YouTube thumbnail in the MP3. To add missing artwork to an existing download, select the same result and save folder again.
- Import existing audio files or an entire folder into My Library (`مكتبتي`). Play local tracks offline with the controls next to each song.
- Get a duplicate warning before downloading when a track matches a YouTube ID or appears to match a song already in your library.
