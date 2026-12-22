import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import reference_learning_pack as pack
from scripts.reference_learning_pack import video_id

URL = 'https://www.youtube.com/watch?v=abcdefghijk'


class ReferenceLearningPackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def make(self, run, http=None):
        def no_network(*_args):
            raise AssertionError('unexpected network call')
        with patch.object(pack.shutil, 'which', return_value='/bin/tool'), \
                patch.object(pack, 'run', run), \
                patch.object(pack, 'http_get', http or no_network):
            return pack.make_pack(URL, self.out)

    def test_youtube_watch_and_short_urls(self):
        self.assertEqual(video_id(URL), 'abcdefghijk')
        self.assertEqual(video_id('https://youtu.be/abcdefghijk'), 'abcdefghijk')

    def test_rejects_non_youtube_and_bad_ids(self):
        for url in ('https://example.com/watch?v=abcdefghijk', 'https://youtube.com/watch?v=bad'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                video_id(url)

    def test_one_failed_language_keeps_the_caption_that_was_written(self):
        def run(cmd, timeout=60):
            self.assertIn('--skip-download', cmd)
            if '--dump-single-json' in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({'id': 'abcdefghijk', 'thumbnail': 'x'}), '')
            if '--write-thumbnail' in cmd:
                (self.out / 'thumbnail.jpg').write_bytes(b'\xff\xd8img')
                return subprocess.CompletedProcess(cmd, 0, '', '')
            (self.out / 'caption.hi.vtt').write_text('WEBVTT\n')
            raise subprocess.CalledProcessError(1, cmd, stderr='ERROR: en: HTTP Error 429')
        report = self.make(run)
        self.assertTrue(report['transcript_collected'])
        self.assertEqual(report['collection_errors'], {'captions': 'ERROR: en: HTTP Error 429'})
        lines = '\n'.join(pack.report_lines(self.out))
        self.assertIn('caption.hi.vtt', lines)
        self.assertNotIn('NOT collected', lines)

    def test_refused_extractor_gives_thumbnail_but_never_claims_a_transcript(self):
        def run(cmd, timeout=60):
            self.assertIn('--dump-single-json', cmd, 'must not retry after a refusal')
            raise subprocess.CalledProcessError(1, cmd, stderr='ERROR: Sign in to confirm\n')

        def http(url, limit):
            return b'\xff\xd8img' if url.startswith('https://i.ytimg.com/') else b'{"title":"T","author_name":"C"}'
        report = self.make(run, http)
        self.assertFalse(report['transcript_collected'])
        self.assertEqual(report['thumbnail_file'], 'thumbnail.jpg')
        self.assertEqual(report['collection_errors'], {'extractor': 'ERROR: Sign in to confirm'})
        self.assertIn('::error title=Transcript::NOT collected', pack.report_lines(self.out))

    def test_missing_evidence_is_an_error_not_silence(self):
        self.assertIn('::error', pack.report_lines(self.out)[0])

    def test_partial_evidence_exits_non_zero(self):
        for captions, code in (([], 3), ([{'file': 'c.vtt'}], 0)):
            result = {'captions': captions, 'frames': [], 'thumbnail_file': 'thumbnail.jpg'}
            with self.subTest(code=code), patch.object(pack, 'make_pack', return_value=result), \
                    patch('sys.argv', ['pack', URL, '--out', str(self.out)]), patch('builtins.print'):
                self.assertEqual(pack.main(), code)


if __name__ == '__main__':
    unittest.main()
