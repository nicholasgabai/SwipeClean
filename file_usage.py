"""Look for local evidence before suggesting what to do with a review item."""
from itertools import islice
from pathlib import Path
import ctypes
import os
import re
import subprocess

SOURCES = {'.sh', '.py', '.r', '.m', '.swift', '.js', '.ts', '.html', '.css', '.xml',
           '.json', '.toml', '.yaml', '.yml', '.plist', '.csv', '.ini', '.cfg', '.txt',
           '.md', '.ipynb', '.psyexp', '.pbxproj', '.c', '.cpp', '.h', '.cs'}
MANIFESTS = {'makefile', 'dockerfile', 'package.json', 'requirements.txt',
             'pyproject.toml', 'cargo.toml', 'cmakelists.txt'}
MAX_FILES = 32
MAX_BYTES = 65536
MAX_ENTRIES = 512


def reference_candidates(folder, cache):
    if cache is not None and folder in cache:
        return cache[folder]
    with os.scandir(folder) as entries:
        if cache is None:
            result = list(islice(entries, MAX_ENTRIES + 1))
        else:
            # A directory rename checks each descendant. Scan its neighborhood once.
            relevant = (entry for entry in entries if not entry.name.startswith('.') and
                        (entry.is_symlink() or Path(entry.name).suffix.lower() in SOURCES or
                         entry.name.lower() in MANIFESTS))
            result = list(islice(relevant, MAX_ENTRIES + 1))
            cache[folder] = result
    return result


def assess(review, item, *, check_handles=True, extra_folders=(), candidate_cache=None):
    path = Path(item['detail'])
    root = next(root for root in review.roots if root in path.parents)
    places = [path.parent]
    if path.parent != root and path.parent.parent != root:
        places.append(path.parent.parent)
    places.extend(folder for folder in extra_folders if folder not in places)
    matches = []
    checked = 0
    opened = 0
    limited = False
    pattern = re.compile(r'(?<![\w.-])' + re.escape(path.name) + r'(?![\w.-])')
    for folder in places:
        try:
            candidates = reference_candidates(folder, candidate_cache)
            limited |= len(candidates) > MAX_ENTRIES
            for entry in sorted(candidates[:MAX_ENTRIES], key=lambda e: e.name):
                source = Path(entry.path)
                if source == path or source.name.startswith('.'):
                    continue
                if not entry.is_symlink() and source.suffix.lower() not in SOURCES and source.name.lower() not in MANIFESTS:
                    continue
                if opened >= MAX_FILES:
                    limited = True
                    break
                try:
                    if entry.is_symlink() and source.resolve() == path:
                        matches.append(dict(path=str(source.relative_to(root.parent)), link=True))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    review.check_location(source)
                    # Respect individual keep decisions as well as kept folders.
                    if review.history.get('file:' + str(source), {}).get('action') == 'keep':
                        continue
                    opened += 1
                    with review.read_regular(source) as stream:
                        sample = stream.read(MAX_BYTES + 1)
                    limited |= len(sample) > MAX_BYTES
                    text = sample[:MAX_BYTES].decode('utf-8-sig', errors='replace')
                    if '\x00' in text:
                        continue
                    checked += 1
                    match = pattern.search(text)
                    if match:
                        line = text.count('\n', 0, match.start()) + 1
                        matches.append(dict(path=str(source.relative_to(root.parent)), line=line))
                except (ValueError, OSError, RuntimeError):
                    continue
        except OSError:
            limited = True
    processes, process_error = open_by(path) if check_handles else ([], False)
    manifest = path.name.lower() in MANIFESTS
    if processes:
        reason = 'Open in ' + ', '.join(processes) + '.'
    elif matches:
        reason = 'Nearby files reference this name. Moving it could break a project.'
    elif manifest:
        reason = 'Tools may load this project configuration file automatically.'
    elif process_error:
        reason = 'Could not check which apps have this item open. Refresh to retry.'
    else:
        reason = 'No open handle or nearby reference found. Other projects or apps may still use it.'
    locked = bool(matches or manifest or processes or process_error)
    return dict(suggestion='Locked' if locked else 'Review manually', locked=locked,
                reason=reason, matches=matches, checked=checked, limited=limited,
                folders=[str(p.relative_to(root.parent)) for p in places])


def process_names_for_path(path):
    # Ask the kernel about this specific file. lsof scans other mounts as well,
    # which can stall or emit unrelated warnings on busy Macs.
    library = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True)
    capacity = 32
    while True:
        pids = (ctypes.c_int * capacity)()
        size = ctypes.sizeof(pids)
        count = library.proc_listpidspath(1, 0, os.fsencode(path), 0, pids, size)  # PROC_ALL_PIDS
        if count < 0:
            raise OSError(ctypes.get_errno(), 'Could not check open file handles.')
        if count < size:
            break
        capacity *= 2
    names = set()
    for pid in pids[:count // ctypes.sizeof(ctypes.c_int)]:
        buf = ctypes.create_string_buffer(256)
        length = library.proc_name(pid, buf, len(buf))
        names.add(os.fsdecode(buf.value) if length > 0 else f'Process {pid}')
    return sorted(names)


def open_by(*paths):
    if len(paths) <= 8:
        try:
            return sorted({name for path in paths for name in process_names_for_path(path)}), False
        except (AttributeError, OSError):
            pass  # Use the existing batch checker if libproc is unavailable.
    try:
        result = subprocess.run(['/usr/sbin/lsof', '-nP', '-Fpc', '--', *map(str, paths)],
                                capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return [], True
    names = {line[1:] for line in result.stdout.decode(errors='replace').splitlines()
             if line.startswith('c')}
    error = result.returncode not in (0, 1) or bool(result.stderr.strip())
    return sorted(names), error


def require_unlocked(review, item):
    result = assess(review, item)
    if result['locked']:
        raise ValueError('Locked. ' + result['reason'])
