import json
import unittest
from pathlib import Path

from music_source import Track, download_command, output_path, parse_search, search_command


class MusicSourceTests(unittest.TestCase):
    def test_search_parses_unicode_and_keeps_rows_with_missing_details(self):
        rows = [
            {"id": "u4hpw13CZ5E", "title": "عالهيلا", "channel": "محمد عساف", "duration": 79},
            {"id": "jNQXAC9IVRw", "title": "Me at the zoo"},
            {"id": "invalid/id", "title": "Not a YouTube video"},
        ]
        output = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows).encode("utf-8")

        self.assertEqual(parse_search(output), [
            Track("u4hpw13CZ5E", "عالهيلا", "محمد عساف", 79),
            Track("jNQXAC9IVRw", "Me at the zoo", "", None),
        ])

    def test_query_is_passed_as_a_single_command_argument(self):
        query = '"محمد عساف" & music'
        self.assertEqual(search_command(query)[-2:], ["--", f"ytsearch20:{query}"])

    def test_search_selects_the_largest_youtube_thumbnail(self):
        small = "https://i.ytimg.com/vi/u4hpw13CZ5E/small.jpg"
        large = "https://i.ytimg.com/vi/u4hpw13CZ5E/large.jpg"
        item = {"id": "u4hpw13CZ5E", "thumbnails": [{"url": small}, {"url": large}]}
        track, = parse_search(json.dumps(item).encode())
        self.assertEqual(track.thumbnail, large)
        self.assertEqual(track.fallback_thumbnail, "https://i.ytimg.com/vi/u4hpw13CZ5E/hqdefault.jpg")

    def test_download_names_keep_unique_ids_and_are_safe_for_windows(self):
        track = Track("u4hpw13CZ5E", 'عساف: أغنية/"نسخة"?', "", None)
        self.assertEqual(output_path(Path("Music"), track).name, "عساف_ أغنية__نسخة__ [u4hpw13CZ5E].mp3")
        self.assertEqual(download_command(track)[-2:], ["--", track.url])

    def test_long_titles_are_truncated_without_splitting_unicode_characters(self):
        track = Track("u4hpw13CZ5E", "🎵" * 100, "", None)
        name = output_path(Path("Music"), track).name
        self.assertLess(len(name.encode("utf-16-le")) // 2, 255)
        self.assertTrue(name.endswith(" [u4hpw13CZ5E].mp3"))


if __name__ == "__main__":
    unittest.main()
