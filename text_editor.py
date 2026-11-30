"""Edit small documents without retaining their contents in review history."""
import codecs
import hashlib
import os
from pathlib import Path
import secrets
import subprocess

from file_moves import checked, LIBC, COPYFILE_METADATA
from file_review import stamp
from file_usage import require_unlocked

TEXT_LIMIT = 1024 * 1024


def decode_document(data):
    for bom, encoding in ((codecs.BOM_UTF8, 'utf-8'), (codecs.BOM_UTF16_LE, 'utf-16-le'),
                          (codecs.BOM_UTF16_BE, 'utf-16-be')):
        if data.startswith(bom):
            break
    else:
        bom, encoding = b'', 'utf-8'
    if not bom and data:
        result = subprocess.run(['/usr/bin/file', '-b', '--mime-type', '-'], input=data[:65536],
                                capture_output=True, timeout=3, check=True)
        mime = result.stdout.strip()
        if not (mime.startswith(b'text/') or mime.endswith((b'json', b'xml', b'javascript')) or
                mime in {b'application/x-empty', b'application/octet-stream'}):
            raise ValueError('Use Show in Finder to edit this format in its Mac app.')
    try:
        text = data[len(bom):].decode(encoding)
    except UnicodeDecodeError:
        raise ValueError('Use Show in Finder to edit binary files or documents in other encodings.') from None
    if any(not c.isprintable() and c not in '\r\n\t' and ord(c) < 160 for c in text):
        raise ValueError('This file contains binary data. Use Show in Finder to choose its editor.')
    return text, encoding, bom


def edit_text(review, item, request):
    path = Path(item['detail'])
    if item['size'] > TEXT_LIMIT:
        raise ValueError('The browser editor supports documents up to 1 MiB. Use Show in Finder for larger files.')
    writing = 'text' in request
    if writing:
        require_unlocked(review, item)
    with review.open_file(item['id'], request.get('stamp')) as source:
        original = source.read(TEXT_LIMIT + 1)
        info = os.fstat(source.fileno())
        if info.st_nlink != 1 or not os.access(path, os.W_OK):
            raise ValueError('This document is linked or read-only.')
        value, encoding, bom = decode_document(original)
        stripped = value.replace('\r\n', '')
        if ('\r\n' in value and ('\n' in stripped or '\r' in stripped)) or ('\n' in stripped and '\r' in stripped):
            raise ValueError('Use Show in Finder to preserve mixed line endings.')
        version = hashlib.sha256(original).hexdigest()
        if not writing:
            return dict(text=value, version=version)
        if request.get('version') != version:
            raise ValueError('The document changed. Reopen it before saving.')
        text = request['text']
        if not isinstance(text, str) or any(ord(c) < 32 and c not in '\r\n\t' for c in text):
            raise ValueError('Enter plain text.')
        newline = '\r\n' if '\r\n' in value else '\r' if '\r' in value else '\n'
        data = bom + text.replace('\r\n', '\n').replace('\r', '\n').replace('\n', newline).encode(encoding)
        if len(data) > TEXT_LIMIT:
            raise ValueError('Edited text exceeds 1 MiB.')
        with review.open_directory(path.parent) as directory:
            name = '.swipeclean-edit-' + secrets.token_hex(16)
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
            try:
                with os.fdopen(fd, 'wb') as output:
                    checked(LIBC.fcopyfile(source.fileno(), fd, None, COPYFILE_METADATA))
                    output.write(data)
                    output.flush()
                    os.fsync(fd)
                source.seek(0)
                current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
                if stamp(current) != item['stamp'] or source.read(TEXT_LIMIT + 1) != original:
                    raise ValueError('The document changed while saving. Reopen it.')
                os.replace(name, path.name, src_dir_fd=directory, dst_dir_fd=directory)
            finally:
                try:
                    os.unlink(name, dir_fd=directory)
                except FileNotFoundError:
                    pass
    return True
