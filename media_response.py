"""Serve a browser media element, including single byte ranges for video seeking."""
import re
from urllib.parse import quote


def bounds(header, size):
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', header)
    if not match or not any(match.groups()) or not size:
        raise ValueError
    first, last = match.groups()
    if first:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    else:
        start, end = max(size - int(last), 0), size - 1
    if start > end:
        raise ValueError
    return start, end


def send_media(handler, stream, mime, size, filename=None):
    with stream:
        start, end = 0, size - 1
        requested = handler.headers.get('Range')
        if requested is not None:
            try:
                start, end = bounds(requested, size)
            except ValueError:
                handler.send_response(416)
                handler.send_header('Content-Range', f'bytes */{size}')
                handler.send_header('Content-Length', '0')
                handler.end_headers()
                return
        handler.send_response(206 if requested is not None else 200)
        handler.send_header('Content-Type', mime)
        if filename is not None:
            handler.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(filename, safe=''))
        handler.send_header('Accept-Ranges', 'bytes')
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.send_header('Content-Security-Policy', "default-src 'none'; sandbox")
        handler.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        if requested is not None:
            handler.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        remaining = end - start + 1
        handler.send_header('Content-Length', str(remaining))
        handler.end_headers()
        if handler.command == 'HEAD':
            return
        stream.seek(start)
        while remaining:
            chunk = stream.read(min(remaining, 128 * 1024))
            if not chunk:
                break
            handler.wfile.write(chunk)
            remaining -= len(chunk)
