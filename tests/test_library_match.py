import tempfile
import unittest
import wave
from pathlib import Path

from mutagen.id3 import TIT2, TPE1
from mutagen.wave import WAVE

from library_match import find_duplicate
from music_source import Track


class LibraryMatchTests(unittest.TestCase):
    def test_exact_video_id_wins_over_filename_match(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            matching_name = root / "Me at the zoo.mp3"
            matching_id = root / "Renamed title [jNQXAC9IVRw].mp3"
            matching_name.touch()
            matching_id.touch()
            track = Track("jNQXAC9IVRw", "Me at the zoo", "jawed", 19)
            self.assertEqual(find_duplicate(track, [matching_name, matching_id]), matching_id)

    def test_imported_filename_folds_accents_and_ignores_lyrics_label(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Ricchi e Poveri - Sarà perché ti amo.mp3"
            path.touch()
            track = Track("m3xfP4M50wo", "Ricchi E Poveri - Sara Perche Ti Amo (Testo / Lyrics)", "7clouds Latin", 185)
            self.assertEqual(find_duplicate(track, [path]), path)

    def test_tagged_track_matches_after_a_filename_change(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "01.wav"
            with wave.open(str(path), "wb") as audio:
                audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
                audio.writeframes(bytes(1600))
            audio = WAVE(path)
            audio.add_tags()
            audio.tags.add(TIT2(encoding=3, text="Song Title"))
            audio.tags.add(TPE1(encoding=3, text="Artist"))
            audio.save()
            track = Track("jNQXAC9IVRw", "Artist - Song Title (Official Audio)", "Label", 19)
            self.assertEqual(find_duplicate(track, [path]), path)
            cover = Track("jNQXAC9IVRw", "Other Artist - Song Title", "Label", 19)
            self.assertIsNone(find_duplicate(cover, [path]))

    def test_missing_files_and_distinct_versions_do_not_match(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            remix = root / "Artist - Song (Remix).mp3"
            remix.touch()
            track = Track("jNQXAC9IVRw", "Artist - Song", "Label", 19)
            self.assertIsNone(find_duplicate(track, [root / "Artist - Song.mp3", remix]))
