"""Lazy, one-directory-at-a-time inventory for SwipeClean."""
from contextlib import contextmanager
import hashlib
import hmac
import os
from pathlib import Path
import stat
from urllib.parse import urlencode

ROOTS = ('Downloads', 'Desktop', 'Documents', 'Pictures', 'Movies', 'Music')
EXCLUDED_DIRS = {'venv', 'node_modules', 'Library', 'Applications', 'System'}
SECRET_SUFFIXES = {'.pem', '.key', '.p12', '.pfx', '.env', '.kdbx'}
SECRET_NAMES = {'id_rsa', 'id_ed25519', 'credentials.json'}
PHOTO_LIBRARIES = {'.photoslibrary', '.photolibrary', '.migratedphotolibrary', '.aplibrary', '.migratedaplibrary'}
MEDIA = {
    '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
    '.gif': 'image/gif', '.webp': 'image/webp', '.avif': 'image/avif',
    '.heic': 'image/heic', '.heif': 'image/heif', '.bmp': 'image/bmp',
    '.mp4': 'video/mp4', '.m4v': 'video/mp4', '.mov': 'video/quicktime',
    '.avi': 'video/x-msvideo', '.mkv': 'video/x-matroska', '.mpg': 'video/mpeg', '.mpeg': 'video/mpeg',
    '.opus': 'audio/ogg', '.caf': 'audio/x-caf', '.m2ts': 'video/mp2t',
    '.webm': 'video/webm', '.ogv': 'video/ogg',
    '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.aac': 'audio/aac',
    '.wav': 'audio/wav', '.ogg': 'audio/ogg', '.oga': 'audio/ogg',
    '.flac': 'audio/flac', '.aif': 'audio/aiff', '.aiff': 'audio/aiff',
}


def hidden(path):
    if path.name.startswith('.'):
        return True
    try:
        return bool(getattr(path.lstat(), 'st_flags', 0) & stat.UF_HIDDEN)
    except FileNotFoundError:
        return False


def stamp(info):
    # Nanosecond times and inode numbers must survive a JavaScript JSON round trip.
    return [str(value) for value in (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)]


class FileReview:
    def __init__(self, home, history, key):
        self.roots = [home / name for name in ROOTS]
        self.organized = home / 'Documents' / 'SwipeClean Organized'
        self.history = history
        self.key = key.encode()
        self.seen = {}
        self.filed = {}

    def check_kept(self, path):
        for part in (path, *path.parents):
            if self.history.get('folder:' + str(part), {}).get('action') == 'keep':
                raise ValueError('This folder is marked safe. Undo its Keep folder decision in history first.')

    def check_location(self, path, *, destination=False):
        self.check_kept(path)
        root = next((r for r in self.roots if path == r or r in path.parents), None)
        if root is None or path.resolve() != path:
            raise ValueError('Location has changed or is outside the review folders.')
        for part in (path, *path.parents):
            if (hidden(part) or part.name.casefold() == 'iphoto library' or part.name in EXCLUDED_DIRS or (part == self.organized and not destination)
                    or part.suffix.lower() in PHOTO_LIBRARIES or part.suffix.lower() in {'.app', '.musiclibrary', '.tvlibrary', '.imovielibrary', '.fcpbundle'} or (part / '.git').exists()):
                raise ValueError('Excluded location.')
            if part == root:
                break
        if path.suffix.lower() in SECRET_SUFFIXES or path.name.lower() in SECRET_NAMES:
            raise ValueError('Excluded file.')

    def ticket(self, item):
        message = repr((item['id'], item['stamp'])).encode()
        return hmac.new(self.key, message, hashlib.sha256).hexdigest()

    def identifier(self, kind, path):
        return kind + ':' + str(path)

    def describe(self, path):
        self.check_location(path)
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            kind = 'folder'
        elif stat.S_ISREG(info.st_mode):
            kind = 'file'
        else:
            return None
        if kind == 'file' and self.filed.get(str(path)) == stamp(info):
            return None
        identifier = self.identifier(kind, path)
        if self.history.get(identifier, {}).get('action') not in (None, 'later'):
            return None
        item = dict(id=identifier, kind=kind, title=path.name, detail=str(path),
                    size=info.st_size, mtime=info.st_mtime, stamp=stamp(info))
        media = MEDIA.get(path.suffix.lower()) if kind == 'file' else None
        if self.history.get(identifier, {}).get('action') == 'later':
            item['deferred'] = self.history[identifier].get('time', 1)
        if kind == 'file':
            item['created'] = getattr(info, 'st_birthtime', None)
            item['extension'] = path.suffix.lower()
        previous = self.seen.get(identifier)
        if previous and previous['stamp'] == item['stamp']:
            media = previous.get('media', media)
        if media:
            item['media'] = media
            item['preview'] = '/api/preview?' + urlencode({'id': identifier, 'ticket': self.ticket(item)})
        self.seen[identifier] = item
        return item

    def validate(self, identifier):
        item = self.seen.get(identifier)
        if not item:
            raise ValueError('Reopen this folder to refresh the review.')
        path = Path(item['detail'])
        self.check_location(path)
        actual = stamp(path.lstat())
        if self.filed.get(str(path)) == actual:
            raise ValueError('This file was already organized.')
        # Directory entries can change while open. A replaced directory has a new identity.
        expected = item['stamp']
        if item['kind'] == 'folder':
            actual, expected = actual[:2], expected[:2]
        if actual != expected:
            raise ValueError('Item changed. Refresh this folder.')
        return item

    def children(self, parent=''):
        return self.listing(parent)['rows']

    def listing(self, parent=''):
        if parent:
            folder = self.validate(parent)
            if folder['kind'] != 'folder':
                raise ValueError('Choose a folder.')
            paths = Path(folder['detail']).iterdir()
        else:
            paths = self.roots
        rows = []
        hidden_entries = []
        total = 0
        for path in paths:
            total += 1
            try:
                if parent and hidden(path):
                    kind = 'Folder' if stat.S_ISDIR(path.lstat().st_mode) else 'Item'
                    hidden_entries.append({'name':path.name, 'kind':kind})
                    continue
                item = self.describe(path)
            except (OSError, ValueError, RuntimeError):
                continue
            if item and (parent or item['kind'] == 'folder'):
                rows.append(item)
        return dict(rows=rows, hidden=hidden_entries, total=total,
                    root=not parent or Path(folder['detail']) in self.roots)

    def open_preview(self, identifier, ticket):
        item = self.seen.get(identifier)
        if not item or not item.get('media') or not hmac.compare_digest(self.ticket(item), ticket):
            raise ValueError('Preview unavailable.')
        stream = self.open_file(identifier, item['stamp'])
        return stream, item['media'], item['size']

    def open_file(self, identifier, expected_stamp):
        item = self.validate(identifier)
        if item['kind'] != 'file' or expected_stamp != item['stamp']:
            raise ValueError('Item changed. Refresh this folder.')
        if self.history.get(identifier, {}).get('action') not in (None, 'later'):
            raise ValueError('Item already reviewed.')
        path = Path(item['detail'])
        stream = self.read_regular(path)
        if stamp(os.fstat(stream.fileno())) != item['stamp']:
            stream.close()
            raise ValueError('File changed. Refresh this folder.')
        return stream

    @staticmethod
    @contextmanager
    def open_directory(path):
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
        directory = os.open(path.anchor, flags)
        try:
            for name in path.parts[1:]:
                child = os.open(name, flags, dir_fd=directory)
                os.close(directory)
                directory = child
            yield directory
        finally:
            os.close(directory)

    def read_regular(self, path):
        with self.open_directory(path.parent) as directory:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise ValueError('Choose a regular file.')
        return os.fdopen(fd, 'rb')

    def create_folder(self, selected, identity, name):
        if not selected:
            raise ValueError('Choose a parent folder first.')
        if not isinstance(name, str) or not name.strip() or '/' in name or not name.isprintable():
            raise ValueError('Enter a single folder name.')
        parent = Path(selected)
        self.check_location(parent, destination=True)
        child = parent / name
        if name.startswith('.'):
            raise ValueError('Choose a visible folder name.')
        self.check_location(child, destination=True)
        with self.open_directory(parent) as directory:
            if stamp(os.fstat(directory))[:2] != identity:
                raise ValueError('The parent folder changed. Open it again.')
            try:
                os.mkdir(name, 0o755, dir_fd=directory)
            except FileExistsError:
                raise ValueError('An item with that name already exists here.') from None
        return dict(path=str(child), name=name)

    def destinations(self, source, selected):
        folder = Path(selected) if selected else None
        identity = None
        problem = ''
        if folder is not None:
            self.check_location(folder, destination=True)
            with self.open_directory(folder) as directory:
                identity = stamp(os.fstat(directory))[:2]
                if folder == source.parent:
                    problem = 'The file is already in this folder.'
                elif os.path.lexists(folder / source.name):
                    problem = 'This folder already contains an item with that name.'
            children = folder.iterdir()
        else:
            children = self.roots
        options = []
        for child in children:
            try:
                if not child.is_dir() or child.is_symlink():
                    continue
                self.check_location(child, destination=True)
                options.append(dict(name=child.name, path=str(child)))
            except (OSError, ValueError):
                continue
        return dict(children=sorted(options, key=lambda x: x['name'].casefold()), identity=identity,
                    destination=str(folder / source.name) if folder else None, problem=problem)
