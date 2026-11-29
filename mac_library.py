"""macOS application inventory and Apple Photos adapter."""
import hashlib
import json
from pathlib import Path
import plistlib
import subprocess
import tempfile
import threading

BUILD_LOCK = threading.Lock()


def applications(roots):
    apps = []
    def walk(folder):
        try:
            children = list(folder.iterdir())
        except OSError:
            return
        for child in children:
            if child.is_symlink() or child.name.startswith('.') or not child.is_dir():
                continue
            if child.suffix.lower() != '.app':
                if not child.suffix:
                    walk(child)
                continue
            metadata = {}
            try:
                with (child / 'Contents/Info.plist').open('rb') as stream:
                    metadata = plistlib.load(stream)
            except (ValueError, OSError, plistlib.InvalidFileException):
                pass
            apps.append(dict(name=child.stem, path=str(child), version=str(metadata.get('CFBundleShortVersionString',''))))
    for folder in roots:
        if not folder.is_symlink():
            walk(folder)
    return sorted(apps, key=lambda a:a['name'].casefold())


def photo_helper(cache):
    src = Path(__file__).with_name('photos_reader.m')
    plist = src.with_name('photos_reader.plist')
    digest = hashlib.sha256(src.read_bytes()+plist.read_bytes()).hexdigest()[:20]
    binary = cache / ('photos-reader-'+digest)
    with BUILD_LOCK:
        if not binary.is_file():
            cache.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=cache) as stage:
                tmp = Path(stage)/'photos-reader'
                subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-framework','Cocoa','-framework','Photos',
                                '-Xlinker','-sectcreate','-Xlinker','__TEXT','-Xlinker','__info_plist',
                                '-Xlinker',str(plist),str(src),'-o',str(tmp)], check=True, timeout=90, capture_output=True)
                subprocess.run(['/usr/bin/codesign','-s','-','-i','local.swipeclean.photos','--force',str(tmp)],
                               check=True, capture_output=True, timeout=20)
                tmp.replace(binary)
    return binary


def photos(cache, action, args):
    try:
        binary = photo_helper(cache)
    except (subprocess.SubprocessError, OSError) as exc:
        raise ValueError('Could not build the Photos reader. Check that the Mac has Xcode Command Line Tools installed.') from exc
    batch = action in ('review', 'delete')
    try:
        result = subprocess.run([binary, action] if batch else [binary, action, *args],
                                input=json.dumps(args).encode() if batch else None,
                                capture_output=True, timeout=180 if action=='delete' else 90)
    except subprocess.TimeoutExpired as exc:
        raise ValueError('Photos timed out. Check the library and review your selection again.') from exc
    if result.returncode:
        raise ValueError('The Photos reader could not finish. Check Photos access on the Mac and retry.')
    return json.loads(result.stdout)
