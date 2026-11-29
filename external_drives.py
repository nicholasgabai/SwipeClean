"""Discover mounted external disks and isolate editable review sessions by volume."""
import hashlib
import json
import hmac
from contextlib import contextmanager
import os
import plistlib
import subprocess
from pathlib import Path

from file_review import FileReview, PHOTO_LIBRARIES, stamp


def mounted_drives():
    drives = {}
    volumes = Path('/Volumes')
    if not volumes.is_dir():
        return drives
    for path in volumes.iterdir():
        if path.name.startswith('.') or path.is_symlink() or not path.is_mount():
            continue
        result = subprocess.run(['/usr/sbin/diskutil', 'info', '-plist', str(path)],
                                capture_output=True, timeout=8)
        if result.returncode:
            continue  # A drive can be ejected during discovery.
        info = plistlib.loads(result.stdout)
        if (info.get('Internal') is False and info.get('MountPoint') == str(path)
                and info.get('DeviceNode', '').startswith('/dev/disk')
                and info.get('BusProtocol') != 'Disk Image'):
            drives[path] = info.get('VolumeUUID')
    return drives


class ExternalDrives(FileReview):
    page_size = 64

    def __init__(self, home, key, discover=mounted_drives):
        super().__init__(home, {}, key)
        self.roots = []
        self.mounts = {}
        self.discover = discover
        self.editors = {}
        self.volumes = {}

    def refresh(self):
        mounts = {}
        rows = []
        volumes = {}
        for path, uuid in sorted(self.discover().items(), key=lambda pair:pair[0].name.casefold()):
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            identity = stamp(info)[:2]
            scope = hashlib.sha256(repr((uuid, identity)).encode()).hexdigest()[:32]
            mounts[path] = (identity, scope)
            item = dict(id='external:'+scope+':folder:'+str(path), kind='folder', title=path.name,
                        detail=str(path), stamp=stamp(info))
            item['editable'] = bool(uuid) and not (os.statvfs(path).f_flag & os.ST_RDONLY)
            volumes[scope] = (path, uuid, item['editable'])
            rows.append(item)
            self.seen[item['id']] = item
        live = {scope for _, scope in mounts.values()}
        self.seen = {i: item for i, item in self.seen.items() if i.split(':', 2)[1] in live}
        self.volumes = volumes
        self.editors = {scope: editor for scope, editor in self.editors.items() if scope in live}
        self.mounts = mounts
        self.roots = list(mounts)
        return dict(rows=rows)

    def editor(self, scope, state):
        if scope not in self.volumes or not self.volumes[scope][2]:
            raise ValueError('Open a connected writable drive in External drives.')
        root, uuid, _ = self.volumes[scope]
        if scope not in self.editors:
            name = hashlib.sha256(uuid.encode()).hexdigest() + '.json'
            self.editors[scope] = DriveReview(root, self.mounts[root][0], state / 'drives' / name,
                                              hmac.new(self.key, scope.encode(), hashlib.sha256).hexdigest())
        editor = self.editors[scope]
        editor.check_mount()
        return editor

    def root_for(self, path):
        for root in self.roots:
            if path == root or root in path.parents:
                return root
        raise ValueError('Drive unavailable. Open External drives to refresh.')

    def identifier(self, kind, path):
        root = self.root_for(path)
        return 'external:' + self.mounts[root][1] + ':' + kind + ':' + str(path)

    def check_location(self, path, *, destination=False):
        if destination:
            raise ValueError('External drives are read-only.')
        root = self.root_for(path)
        try:
            actual = stamp(root.lstat())[:2]
        except FileNotFoundError:
            actual = []
        if actual != self.mounts[root][0]:
            raise ValueError('Drive disconnected or changed. Open External drives to refresh.')
        if path.lstat().st_dev != int(actual[0]):
            raise ValueError('This item is on another volume.')
        super().check_location(path)

    def page(self, parent, offset):
        if not parent:
            return self.refresh()
        folder = self.validate(parent)
        if folder['kind'] != 'folder' or offset < 0:
            raise ValueError('Choose a drive or folder.')
        path = Path(folder['detail'])
        # Anchor enumeration to the validated directory, even during an eject or rename.
        with self.open_directory(path) as fd:
            if stamp(os.fstat(fd))[:2] != folder['stamp'][:2]:
                raise ValueError('Folder changed. Refresh the drive list.')
            with os.scandir(fd) as entries:
                names = []
                for entry in entries:
                    if entry.name.startswith('.') or entry.is_symlink():
                        continue
                    directory = entry.is_dir(follow_symlinks=False)
                    if directory or entry.is_file(follow_symlinks=False):
                        names.append((not directory, entry.name))
        names.sort(key=lambda entry:(entry[0], entry[1].casefold(), entry[1]))
        rows = []
        for is_file, name in names[offset:offset+self.page_size]:
            child = path / name
            try:
                if not is_file and (child.suffix.lower() in PHOTO_LIBRARIES or name.casefold() == 'iphoto library'):
                    rows.append(dict(kind='library', title=name))
                else:
                    item = self.describe(child)
                    if item:
                        rows.append(item)
            except (OSError, ValueError, RuntimeError):
                continue
        self.validate(parent)
        return dict(rows=rows, previous=max(0, offset-self.page_size),
                    next=offset+self.page_size if offset+self.page_size < len(names) else None)


class DriveReview(FileReview):
    """The normal review workflow restricted to one mounted filesystem."""
    def __init__(self, root, identity, database, key):
        super().__init__(root, json.loads(database.read_text()) if database.exists() else {}, key)
        self.roots = [root]
        self.root = root
        self.identity = identity
        self.database = database
        self.quarantine = root / '.swipeclean-quarantine'
        self.filed = {r['dest']:r['dest_stamp'] for r in self.history.values() if r.get('action') == 'organize'}

    def save(self):
        self.database.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
        temp = self.database.with_suffix('.tmp')
        temp.write_text(json.dumps(self.history))
        temp.replace(self.database)

    def check_mount(self):
        if stamp(self.root.lstat())[:2] != self.identity:
            raise ValueError('Drive changed. Reopen External drives.')
        if os.statvfs(self.root).f_flag & os.ST_RDONLY:
            raise ValueError('macOS mounted this drive read-only.')

    def check_location(self, path, *, destination=False):
        self.check_mount()
        parts = path.relative_to(self.root).parts
        if parts and parts[0].casefold() in {'backups.backupdb','system volume information','$recycle.bin','windows'}:
            raise ValueError('This system or backup folder is protected.')
        super().check_location(path, destination=destination)
        existing = path if path.exists() else path.parent
        if str(existing.lstat().st_dev) != self.identity[0]:
            raise ValueError('Choose a folder on this drive.')

    @contextmanager
    def open_directory(self, path):
        self.check_mount()
        path.relative_to(self.root)
        with super().open_directory(path) as fd:
            if str(os.fstat(fd).st_dev) != self.identity[0]:
                raise ValueError('This directory is on another volume.')
            yield fd

    def ensure_quarantine(self):
        with self.open_directory(self.root) as fd:
            try:
                os.mkdir(self.quarantine.name, mode=0o700, dir_fd=fd)
            except FileExistsError:
                pass
        with self.open_directory(self.quarantine):
            pass
