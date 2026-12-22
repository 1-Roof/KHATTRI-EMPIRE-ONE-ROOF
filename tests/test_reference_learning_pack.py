import unittest
from unittest.mock import patch
from scripts.reference_learning_pack import video_id

class ReferenceLearningPackTests(unittest.TestCase):
    def test_youtube_watch_and_short_urls(self):
        self.assertEqual(video_id('https://www.youtube.com/watch?v=abcdefghijk'), 'abcdefghijk')
        self.assertEqual(video_id('https://youtu.be/abcdefghijk'), 'abcdefghijk')

    def test_rejects_non_youtube_and_bad_ids(self):
        for url in ('https://example.com/watch?v=abcdefghijk', 'https://youtube.com/watch?v=bad'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                video_id(url)

if __name__ == '__main__': unittest.main()
