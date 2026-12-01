"""Finding a concrete YouTube video without network access (pages are small synthetic samples)."""
from unittest import TestCase
from unittest.mock import patch
from urllib.error import URLError

from jesse.engine import play_video
from jesse.youtube import channel_videos, find_video, search_results

SEARCH = ('{"videoRenderer":{"videoId":"SHORTSHORT1","navigationEndpoint":{"url":"/shorts/SHORTSHORT1"}}},'
          '{"videoRenderer":{"videoId":"6C-xmYnZ_Rc","title":{"runs":[{"text":"Drive Around Earth \\u0026 Keep It!"}]},'
          '"ownerText":{"runs":[{"text":"MrBeast","navigationEndpoint":{"browseEndpoint":{"canonicalBaseUrl":"/@MrBeast"}}}]}}},'
          '{"videoRenderer":{"videoId":"4W6--WFFGYY","title":{"runs":[{"text":"Bank Heist"}]}}}')
CHANNEL = ('{"lockupViewModel":{"contentImage":{},"metadata":{"lockupMetadataViewModel":{"title":{"content":"Newest upload"}}},'
           '"contentId":"PHSsdHu2Er0","contentType":"LOCKUP_CONTENT_TYPE_VIDEO"}},'
           '{"lockupViewModel":{"metadata":{"lockupMetadataViewModel":{"title":{"content":"Older"}}},'
           '"contentId":"q6fgVVmdpgY","contentType":"LOCKUP_CONTENT_TYPE_VIDEO"}}')


class FindsTheRightVideo(TestCase):
    def test_parses_results_and_skips_shorts(self):
        self.assertEqual(search_results(SEARCH)[0], ("6C-xmYnZ_Rc", "Drive Around Earth & Keep It!", "/@MrBeast"))
        self.assertEqual(channel_videos(CHANNEL), [("PHSsdHu2Er0", "Newest upload"), ("q6fgVVmdpgY", "Older")])

    def test_newer_search_layout(self):
        # Variant seen on YouTube: a metadata row's contentType comes before the lockup's own.
        page = ('{"lockupViewModel":{"metadata":{"contentType":"METADATA_ROW_CONTENT_TYPE_BYLINE",'
                '"lockupMetadataViewModel":{"title":{"content":"Blinding Lights"}}},"canonicalBaseUrl":"/@TheWeeknd",'
                '"contentId":"4NRXx6U8ABQ","contentType":"LOCKUP_CONTENT_TYPE_VIDEO"}}')
        self.assertEqual(search_results(page), [("4NRXx6U8ABQ", "Blinding Lights", "/@TheWeeknd")])

    def test_top_and_newest(self):
        fetch = lambda url: CHANNEL if url.endswith("/videos") else SEARCH
        self.assertEqual(find_video("mrbeast", fetch=fetch)[2], "https://www.youtube.com/watch?v=6C-xmYnZ_Rc")
        newest = find_video("mrbeast", newest=True, fetch=fetch)
        self.assertEqual(newest, ("website", "Newest upload", "https://www.youtube.com/watch?v=PHSsdHu2Er0"))
        seen = []
        find_video("mrbeast", newest=True, channel="@MrBeast", fetch=lambda url: seen.append(url) or CHANNEL)
        self.assertEqual(seen, ["https://www.youtube.com/@MrBeast/videos"])

    def test_offline_falls_back_to_a_page(self):
        def offline(url):
            raise URLError("offline")
        self.assertIsNone(find_video("mrbeast", fetch=offline))
        with patch("jesse.engine.find_video", return_value=None):
            self.assertEqual(play_video(("youtube_play", "mrbeast", "newest"))[2], "https://www.youtube.com/@MrBeast/videos")
            self.assertEqual(play_video(("youtube_play", "Mr Beast", "top"))[2], "https://www.youtube.com/@MrBeast")
            self.assertEqual(play_video(("youtube_play", "zwarte gaten", "top"))[0], "youtube_search")
        with patch("jesse.engine.find_video", return_value=("website", "Video", "https://www.youtube.com/watch?v=abcdefghijk")) as found:
            self.assertEqual(play_video(("youtube_play", "ishowspeed", "newest"))[2], "https://www.youtube.com/watch?v=abcdefghijk")
            found.assert_called_once_with("ishowspeed", newest=True, channel="@IShowSpeed")
