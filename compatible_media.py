"""On-demand local video conversion for browsers with limited codec support."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

VIDEO_LIMIT = 2 * 1024**3


class VideoPreviews:
    """Keep one anonymous, completed MP4. Active readers own independent handles."""
    def __init__(self):
        self.converting = threading.Lock()
        self.lock = threading.Lock()
        self.directory = None
        self.ticket = None

    def prepare(self, stream, size, ticket):
        if not 0 < size <= VIDEO_LIMIT:
            raise ValueError('Compatible playback supports videos up to 2 GiB.')
        with self.lock:
            if ticket == self.ticket:
                return
        if not self.converting.acquire(blocking=False):
            raise ValueError('Another video is converting. Try again after it finishes.')
        try:
            with tempfile.TemporaryDirectory() as stage:
                source = Path(stage) / 'source.mov'
                target = Path(stage) / 'preview.m4v'
                if shutil.disk_usage(stage).free < 2 * size + 100 * 1024**2:
                    raise ValueError('The Mac needs more temporary disk space to convert this video.')
                with source.open('wb') as copy:
                    remaining = size
                    while remaining:
                        chunk = stream.read(min(remaining, 1024**2))
                        if not chunk:
                            raise ValueError('The video changed. Refresh the folder.')
                        copy.write(chunk)
                        remaining -= len(chunk)
                try:
                    result = subprocess.run(['/usr/bin/avconvert', '--source', str(source),
                                             '--preset', 'PresetAppleM4V720pHD', '--output', str(target)],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
                except subprocess.TimeoutExpired:
                    raise ValueError('The Mac could not finish converting this video within ten minutes.') from None
                if result.returncode or not target.is_file() or not target.stat().st_size:
                    raise ValueError('macOS could not decode this video. Try opening the original in a player that supports its codec.')
                with self.lock:
                    if self.directory is None:
                        self.directory = tempfile.TemporaryDirectory()
                    os.replace(target, Path(self.directory.name) / 'preview.m4v')
                    self.ticket = ticket
        finally:
            self.converting.release()

    def open(self, ticket):
        with self.lock:
            if self.directory is None or ticket != self.ticket:
                raise ValueError('Prepare this compatible preview again.')
            stream = (Path(self.directory.name) / 'preview.m4v').open('rb')
            return stream, 'video/mp4', os.fstat(stream.fileno()).st_size
