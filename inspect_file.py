"""Read a bounded sample to identify an item and show an on-demand preview."""
import base64
import codecs
from pathlib import Path
import subprocess
import tempfile

from file_review import MEDIA

SAMPLE_BYTES = 16 * 1024
TEXT_CHARS = 4000
PDF_LIMIT = 24 * 1024 * 1024


def text_excerpt(sample, complete):
    encoding = 'utf-8-sig'
    if sample.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = 'utf-16'
    try:
        text = codecs.getincrementaldecoder(encoding)().decode(sample, final=complete)
    except UnicodeDecodeError:
        return None
    if any(not ch.isprintable() and ch not in '\t\r\n' for ch in text):
        return None
    return {'text': text[:TEXT_CHARS], 'truncated': not complete or len(text) > TEXT_CHARS}


def first_pdf_page(stream, size):
    if size > PDF_LIMIT:
        return {'message': 'First-page previews are available for PDFs up to 24 MiB.'}
    with tempfile.TemporaryDirectory() as directory:
        thumbnail = Path(directory) / 'page.png'
        source = Path(directory) / 'source.pdf'
        try:
            stream.seek(0)
            source.write_bytes(stream.read(size))
            result = subprocess.run(
                ['/usr/bin/sips', '-s', 'format', 'png', '-Z', '960', str(source), '--out', str(thumbnail)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
            )
            if result.returncode == 0 and thumbnail.is_file() and thumbnail.stat().st_size <= 5 * 1024 * 1024:
                return {'image': 'data:image/png;base64,' + base64.b64encode(thumbnail.read_bytes()).decode('ascii')}
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {'message': 'This PDF could not be previewed. It may be encrypted or unreadable.'}


def heif_preview(stream, size):
    if size > 128 * 1024**2:
        return {'message': 'HEIC previews support images up to 128 MiB.'}
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / 'image.heic'
        target = Path(directory) / 'preview.jpg'
        stream.seek(0)
        with source.open('wb') as copy:
            remaining = size
            while remaining:
                chunk = stream.read(min(1024**2, remaining))
                if not chunk:
                    return {'message': 'The image changed. Refresh the folder.'}
                copy.write(chunk)
                remaining -= len(chunk)
        try:
            result = subprocess.run(['/usr/bin/sips', '-Z', '2048', '-s', 'format', 'jpeg', str(source),
                                     '--out', str(target)], capture_output=True, timeout=30)
            if result.returncode == 0 and target.is_file() and 0 < target.stat().st_size <= 12 * 1024**2:
                return {'image': 'data:image/jpeg;base64,' + base64.b64encode(target.read_bytes()).decode('ascii'),
                        'imageLabel': 'JPEG preview'}
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {'message': 'macOS could not decode this HEIC image.'}


def inspect_file(stream, item):
    sample = stream.read(SAMPLE_BYTES)
    result = {}
    try:
        kind = subprocess.run(['/usr/bin/file', '-b', '-'], input=sample, capture_output=True, timeout=2)
        if kind.returncode == 0:
            result['detected'] = kind.stdout.decode('utf-8', 'replace').strip()[:350]
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        mime = subprocess.run(['/usr/bin/file', '-b', '--mime-type', '-'], input=sample,
                              capture_output=True, timeout=2)
        if mime.returncode == 0:
            result['mime'] = mime.stdout.decode('ascii', 'replace').strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    if not sample:
        result['message'] = 'This file is empty.'
    elif (item.get('extension') in ('.heic', '.heif') or result.get('mime') in ('image/heic', 'image/heif')
          or (sample[4:8] == b'ftyp' and sample[8:12] in (b'heic', b'heix', b'mif1', b'msf1'))):
        result.update(heif_preview(stream, item['size']))
    elif sample[4:8] == b'ftyp' and item.get('extension') in ('.mp4', '.mov', '.m4v'):
        result['media'] = item.get('media') or 'video/mp4'
    elif result.get('mime') in MEDIA.values():
        result['media'] = result['mime']
    elif item.get('media') and (result.get('mime') in (None, 'application/octet-stream')
                                or result['mime'].split('/')[0] == item['media'].split('/')[0]):
        result['media'] = item['media']
    elif sample.startswith(b'%PDF-'):
        result.update(first_pdf_page(stream, item['size']))
    else:
        result.update(text_excerpt(sample, len(sample) == item['size']) or
                      {'message': 'A content preview is unavailable for this format.'})
    return result
