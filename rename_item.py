"""Rename a reviewed item in its own directory and preserve reversible history."""
import os
from pathlib import Path
import secrets
import stat
import time

from file_moves import rename_exclusive
from file_review import stamp
from file_usage import assess, open_by


def check_rename(review, path):
    paths = [path]
    snapshot = {}
    for entry in paths:
        # Finder metadata can accompany an otherwise ordinary folder.
        if entry.name != '.DS_Store' or entry == path:
            review.check_location(entry)
        info = entry.lstat()
        snapshot[entry] = stamp(info)
        if stat.S_ISDIR(info.st_mode):
            if os.path.ismount(entry):
                raise ValueError('A mounted volume cannot be renamed here.')
            with os.scandir(entry) as children:
                for child in children:
                    if len(paths) >= 256:
                        raise ValueError('This folder is too large for the dependency check (256 items).')
                    paths.append(Path(child.path))
        elif not stat.S_ISREG(info.st_mode):
            raise ValueError('This folder contains a link or special file.')
    users, error = open_by(*paths)
    if users or error:
        raise ValueError('Locked. ' + ('Open in ' + ', '.join(users) if users else 'Could not check open handles.'))
    for entry in paths:
        if entry.name == '.DS_Store':
            continue
        if review.history.get('file:'+str(entry), {}).get('action') == 'keep':
            raise ValueError('Locked. This folder contains a file marked Keep.')
        result = assess(review, {'detail':str(entry)}, check_handles=False, extra_folders=(path.parent,))
        if result['locked'] or result['limited']:
            raise ValueError('Locked. ' + (result['reason'] if result['locked'] else 'The reference search was incomplete.') + ' (' + entry.name + ')')
    return snapshot


def remap_history(history, source, target, omit):
    def mapped(value):
        p = Path(value)
        return str(target / p.relative_to(source)) if p == source or source in p.parents else value

    updated = {}
    for key, record in history.items():
        if key == omit:
            continue
        row = record.copy()
        prefix, _, value = key.partition(':')
        if prefix in ('folder', 'file') and value.startswith('/'):
            key = prefix + ':' + mapped(value)
            row['id'] = key
        for field in ('original','dest'):
            value = row.get(field)
            # Earlier renames at this exact path must be undone in reverse order.
            if value and not (row.get('action') == 'rename' and value == str(source)):
                row[field] = mapped(value)
        if key in updated:
            raise ValueError('The destination conflicts with an existing review decision.')
        updated[key] = row
    return updated


def rename_item(review, source, name, expected, save, undo_id=None):
    if source in review.roots or not isinstance(name, str) or not name.strip() or name.startswith('.') or '/' in name or not name.isprintable():
        raise ValueError('Choose a review item and enter one visible name.')
    target = source.with_name(name)
    if source == target:
        raise ValueError('Enter a different name.')
    review.check_location(source)
    review.check_location(target)
    snapshot = check_rename(review, source)
    if undo_id is None and review.history.get('file:'+str(source),{}).get('action') not in (None,'later'):
        raise ValueError('This file has already been reviewed.')
    old = review.history.copy()
    updated = remap_history(old, source, target, undo_id)
    with review.open_directory(source.parent) as directory:
        if any(stamp(path.lstat()) != previous for path, previous in snapshot.items()):
            raise ValueError('The item or its contents changed during the dependency check.')
        info = os.stat(source.name, dir_fd=directory, follow_symlinks=False)
        actual = stamp(info)
        directory_item = stat.S_ISDIR(info.st_mode)
        if not expected or (actual[:2] != expected[:2] if directory_item else actual != expected):
            raise ValueError('Item changed. Refresh the folder.')
        if undo_id is None:
            key = ('folder:' if directory_item else 'file:')+'rename:'+secrets.token_hex(16)
            updated[key] = dict(id=key, action='rename', original=str(source), dest=str(target),
                                dest_stamp=actual, time=time.time())
        rename_exclusive(directory, source.name, directory, target.name)
        if undo_id is None:
            updated[key]['dest_stamp'] = stamp(os.stat(target.name, dir_fd=directory, follow_symlinks=False))
        review.history.clear()
        review.history.update(updated)
        try:
            save()
        except OSError:
            rename_exclusive(directory, target.name, directory, source.name)
            review.history.clear()
            review.history.update(old)
            raise
    review.filed = {r['dest']:r['dest_stamp'] for r in updated.values()
                    if r.get('action')=='organize' and r.get('dest_stamp')}
    for key, row in list(review.seen.items()):
        path = Path(row['detail'])
        if path in (source,target) or source in path.parents or target in path.parents:
            del review.seen[key]
    return str(target)
