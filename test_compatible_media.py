import base64
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zlib

from compatible_media import VideoPreviews
from inspect_file import inspect_file


@unittest.skipUnless(os.environ.get('SWIPECLEAN_TEST_MEDIA') == '1', 'requires macOS media services')
class MediaTests(unittest.TestCase):
    def test_heic_and_compatible_video(self):
        def chunk(kind, data):
            return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

        with tempfile.TemporaryDirectory() as stage:
            folder = Path(stage)
            png = folder/'sample.png'
            png.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB',32,32,8,2,0,0,0)) +
                            chunk(b'IDAT',zlib.compress((b'\0'+bytes([50,100,200])*32)*32)) + chunk(b'IEND',b''))
            heic = folder/'sample.HEIC'
            subprocess.run(['/usr/bin/sips','-s','format','heic',png,'--out',heic], check=True, capture_output=True)
            with heic.open('rb') as stream:
                result = inspect_file(stream, {'extension':'.heic','size':heic.stat().st_size})
            self.assertTrue(base64.b64decode(result['image'].split(',')[1]).startswith(b'\xff\xd8\xff'))
            movie = folder/'sample.mov'
            subprocess.run(['/usr/bin/xcrun','swift',Path(__file__).parent/'tests/make_video.swift',movie],
                           check=True, timeout=180)
            cache = VideoPreviews()
            with movie.open('rb') as stream:
                cache.prepare(stream, movie.stat().st_size, 'sample')
            self.addCleanup(cache.directory.cleanup)
            stream, mime, size = cache.open('sample')
            with stream:
                data = stream.read()
            self.assertEqual((size,mime),(len(data),'video/mp4'))
            self.assertIn(b'avc1',data)
            with self.assertRaises(ValueError):
                cache.open('changed')
