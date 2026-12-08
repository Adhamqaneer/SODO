import os
import re
import shutil
import tempfile
from pathlib import Path

from mutagen import MutagenError
from mutagen.id3 import ID3, ID3NoHeaderError
from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from music_source import Track, convert_command, download_command, output_path


class ProcessJob(QObject):
    succeeded = Signal(bytes)
    failed = Signal(str)
    progress = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.read_stdout)
        self.process.finished.connect(self.finish)
        self.process.errorOccurred.connect(self.process_error)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(lambda: self.cancel("انتهت مهلة الاتصال. جرّب مرة ثانية."))

    @property
    def busy(self) -> bool:
        return self.process.state() != QProcess.ProcessState.NotRunning

    def start(self, command, *, folder=None, timeout=0):
        self.output = bytearray()
        self.progress_buffer = b""
        self.cancel_message = ""
        self.process.setWorkingDirectory(str(folder) if folder else "")
        if timeout:
            self.timer.start(timeout)
        self.process.start(command[0], command[1:])

    def read_stdout(self):
        chunk = bytes(self.process.readAllStandardOutput())
        self.output.extend(chunk)
        lines = (self.progress_buffer + chunk).split(b"\n")
        self.progress_buffer = lines.pop()
        for line in lines:
            match = re.match(rb"MP_PROGRESS:\s*(\d+)(?:\.\d+)?%", line)
            if match:
                self.progress.emit(min(100, int(match[1])))

    def cancel(self, message="تم إلغاء العملية."):
        if self.busy:
            self.cancel_message = message
            self.process.kill()

    def finish(self, code, status):
        self.timer.stop()
        self.read_stdout()
        errors = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace")
        if self.cancel_message:
            self.failed.emit(self.cancel_message)
        elif code == 0 and status == QProcess.ExitStatus.NormalExit:
            self.succeeded.emit(bytes(self.output))
        else:
            lines = errors.strip().splitlines()
            self.failed.emit(lines[-1] if lines else "تعذّر إكمال العملية.")

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.timer.stop()
            self.failed.emit(self.process.errorString())


class DownloadJob(QObject):
    status = Signal(str)
    progress = Signal(int)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fetch = ProcessJob(self)
        self.convert = ProcessJob(self)
        self.fetch.progress.connect(self.progress)
        self.fetch.succeeded.connect(self.start_conversion)
        self.convert.succeeded.connect(self.publish)
        self.fetch.failed.connect(self.fail)
        self.convert.failed.connect(self.conversion_failed)
        self.staging = None

    @property
    def busy(self) -> bool:
        return self.staging is not None

    def start(self, track: Track, folder: Path):
        self.track = track
        self.destination = output_path(folder, track)
        self.existing = None
        try:
            if self.destination.is_file():
                self.existing = self.destination.stat()
                if ID3(self.destination).getall("APIC"):
                    self.status.emit("الملف موجود مسبقًا مع الغلاف في هذا المجلد.")
                    self.completed.emit(str(self.destination))
                    return
        except ID3NoHeaderError:
            pass
        except (OSError, MutagenError) as error:
            self.failed.emit(f"تعذّر قراءة الملف الموجود. {error}")
            return

        self.ffmpeg = shutil.which("ffmpeg")
        if not self.ffmpeg:
            runtime = Path(__file__).resolve().parent / ".runtime" / "ffmpeg"
            self.ffmpeg = next((str(path) for path in runtime.glob("*/bin/ffmpeg.exe")), None)
        if not self.ffmpeg:
            self.failed.emit("FFmpeg مش موجود. أضف ffmpeg إلى PATH حتى تقدر تحفظ بصيغة MP3.")
            return

        try:
            self.staging = tempfile.TemporaryDirectory(prefix=".music-", dir=folder)
        except OSError as error:
            self.failed.emit(f"ما قدرنا نكتب في المجلد المختار. {error}")
            return
        self.status.emit("جاري تنزيل الغلاف للملف الموجود…" if self.existing else f"جاري تنزيل {track.title}")
        self.fetch.start(download_command(track, cover_only=self.existing is not None), folder=self.staging.name)

    def start_conversion(self, _output):
        folder = Path(self.staging.name)
        sources = [self.destination] if self.existing else list(folder.glob("source.*"))
        if len(sources) != 1:
            self.fail("لم يرجع المصدر ملفًا صوتيًا قابلًا للتحويل.")
            return
        self.cover = next(folder.glob("cover.*"), None)
        if self.existing and self.cover is None:
            self.fail("ما توفّرت صورة غلاف لهذا الملف.")
            return
        self.source = sources[0]
        self.run_conversion()

    def run_conversion(self):
        self.status.emit("جاري إضافة الغلاف…" if self.existing else "جاري التحويل إلى MP3…")
        filename = "with-cover.mp3" if self.cover is not None else "audio.mp3"
        self.encoded = Path(self.staging.name) / filename
        command = convert_command(self.ffmpeg, self.source, self.encoded, self.track,
                                  cover=self.cover, copy_audio=self.existing is not None)
        self.convert.start(command)

    def conversion_failed(self, message):
        if self.cover is not None and not self.existing and not self.convert.cancel_message:
            self.cover = None
            self.run_conversion()
        else:
            self.fail(message)

    def publish(self, _output):
        try:
            if self.existing:
                current = self.destination.stat()
                if (not os.path.samestat(self.existing, current)
                        or self.existing.st_mtime_ns != current.st_mtime_ns
                        or self.existing.st_size != current.st_size):
                    self.fail("الملف تغيّر أثناء تنزيل الغلاف. جرّب مرة ثانية.")
                    return
                os.replace(self.encoded, self.destination)
            else:
                # On Windows, rename fails if the destination already exists.
                os.rename(self.encoded, self.destination)
        except FileExistsError:
            self.cleanup()
            self.status.emit("الملف موجود مسبقًا في هذا المجلد.")
            self.completed.emit(str(self.destination))
        except OSError as error:
            self.fail(f"تعذّر حفظ ملف MP3. {error}")
        else:
            self.cleanup()
            if self.existing:
                self.status.emit("تمت إضافة الغلاف إلى الملف الموجود.")
            else:
                message = f"تم الحفظ في {self.destination.parent}"
                self.status.emit(message if self.cover is not None else f"{message} — تعذّر إرفاق الغلاف.")
            self.completed.emit(str(self.destination))

    def cleanup(self):
        if self.staging:
            staging, self.staging = self.staging, None
            try:
                staging.cleanup()
            except OSError:
                # A removable drive may have been disconnected during the job.
                pass

    def fail(self, message):
        self.cleanup()
        self.failed.emit(message)

    def cancel(self):
        self.fetch.cancel("تم إلغاء التنزيل.")
        self.convert.cancel("تم إلغاء التنزيل.")
