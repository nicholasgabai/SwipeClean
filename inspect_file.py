"""Read a bounded sample to identify an item and show an on-demand preview."""
import base64
import codecs
from pathlib import Path
import subprocess
import tempfile
import zipfile
from xml.etree import ElementTree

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


def image_preview(stream, size, extension):
    if size > 128 * 1024**2:
        return {'message': 'Converted image previews support images up to 128 MiB.'}
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / ('image' + extension)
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
    return {'message': 'macOS could not decode this image. Use Show in Finder to open the original.'}


def document_preview(stream, item):
    if item['size'] > 32 * 1024**2:
        return {'message': 'Document and archive previews support files up to 32 MiB.'}
    ext = item['extension']
    def xml(archive, name):
        with archive.open(name) as entry:
            data = entry.read(1024**2 + 1)
        if len(data) > 1024**2 or b'<!DOCTYPE' in data.upper():
            raise ValueError
        return ElementTree.fromstring(data)

    try:
        with zipfile.ZipFile(stream) as archive:
            if ext == '.zip':
                names = archive.namelist()
                excerpt = '\n'.join(names[:100])
                label = 'Archive contents'
                limited = len(names) > 100
            elif ext == '.xlsx':
                sheet = xml(archive, 'xl/worksheets/sheet1.xml')
                shared = []
                if 'xl/sharedStrings.xml' in archive.namelist():
                    shared = [''.join(node.itertext()) for node in xml(archive, 'xl/sharedStrings.xml')]
                rows = []
                for row in sheet.iterfind('.//{*}row'):
                    values = []
                    for cell in row.iterfind('{*}c'):
                        value = cell.findtext('{*}v', '')
                        if cell.get('t') == 's':
                            value = shared[int(value)]
                        elif cell.get('t') == 'inlineStr':
                            value = ''.join(cell.itertext())
                        values.append(value)
                    rows.append('\t'.join(values))
                    if len(rows) == 41:
                        break
                excerpt = '\n'.join(rows[:40])
                label, limited = 'First worksheet', len(rows) > 40
            else:
                name = {'.docx':'word/document.xml','.pptx':'ppt/slides/slide1.xml','.odt':'content.xml'}[ext]
                tree = xml(archive, name)
                excerpt = '\n'.join(''.join(p.itertext()) for p in tree.iterfind('.//{*}p'))
                label = 'First slide' if ext == '.pptx' else 'Document text'
                limited = False
            return {'text':excerpt[:TEXT_CHARS], 'label':label, 'truncated':limited or len(excerpt)>TEXT_CHARS}
    except (OSError, ValueError, KeyError, IndexError, RuntimeError, zipfile.BadZipFile, ElementTree.ParseError):
        return {'message':'This document could not be previewed. Use Show in Finder to open the original.'}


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
        result.update(image_preview(stream, item['size'], '.heic'))
    elif item.get('extension') in {'.tif','.tiff','.dng','.cr2','.cr3','.nef','.arw','.orf','.rw2','.raf','.psd','.icns'}:
        result.update(image_preview(stream, item['size'], item['extension']))
    elif sample.startswith(b'PK') and item.get('extension') in {'.docx','.pptx','.xlsx','.odt','.zip'}:
        result.update(document_preview(stream, item))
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
