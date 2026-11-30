"""Move a reviewed Mac file without replacing an existing destination."""
import ctypes
import errno
import os
import secrets
import stat

from file_review import stamp

LIBC = ctypes.CDLL(None, use_errno=True)
RENAME_EXCL = 4
COPYFILE_METADATA = 7  # ACLs, stat information and extended attributes.
COPYFILE_ALL = 15  # ACLs, stat information, extended attributes, and file contents.


def checked(result):
    if result != 0:
        number = ctypes.get_errno()
        if number == errno.EEXIST:
            raise FileExistsError('The destination name is already in use.')
        raise OSError(number, os.strerror(number))


def rename_exclusive(source_dir, name, destination_dir, target):
    if (name != target and name.casefold() == target.casefold()
            and os.path.samestat(os.fstat(source_dir), os.fstat(destination_dir))):
        try:
            old = os.stat(name, dir_fd=source_dir, follow_symlinks=False)
            new = os.stat(target, dir_fd=destination_dir, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if os.path.samestat(old, new) and target not in os.listdir(destination_dir):
                os.rename(name, target, src_dir_fd=source_dir, dst_dir_fd=destination_dir)
                return
    result = LIBC.renameatx_np(source_dir, os.fsencode(name), destination_dir, os.fsencode(target), RENAME_EXCL)
    if result == 0 or ctypes.get_errno() not in (errno.ENOTSUP, errno.EOPNOTSUPP):
        checked(result)
        return
    # exFAT lacks exclusive rename. Claim the final name before copying and
    # keep the original until the new file has been flushed and verified.
    info = os.stat(name, dir_fd=source_dir, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode):
        if stat.S_ISDIR(info.st_mode):
            # Reserve an empty directory exclusively. POSIX directory rename
            # can replace it in one operation, including a populated source.
            os.mkdir(target, 0o700, dir_fd=destination_dir)
            reserved = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=destination_dir)
            try:
                def still_reserved():
                    return os.path.samestat(os.fstat(reserved), os.stat(target, dir_fd=destination_dir, follow_symlinks=False))
                if not still_reserved() or not os.path.samestat(info, os.stat(name, dir_fd=source_dir, follow_symlinks=False)):
                    raise ValueError('Folder changed before renaming.')
                os.rename(name, target, src_dir_fd=source_dir, dst_dir_fd=destination_dir)
            except Exception:
                if still_reserved():
                    try:
                        os.rmdir(target, dir_fd=destination_dir)
                    except OSError:
                        pass  # Leave any concurrently added contents intact.
                raise
            finally:
                os.close(reserved)
            return
        raise ValueError('This filesystem cannot safely rename this item.')
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=source_dir), 'rb') as source:
        expected = stamp(os.fstat(source.fileno()))
        if expected != stamp(info):
            raise ValueError('Source changed before copying.')
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=destination_dir)
        with os.fdopen(fd, 'wb') as output:
            created = os.fstat(fd)
            try:
                checked(LIBC.fcopyfile(source.fileno(), fd, None, COPYFILE_ALL))
                os.fsync(fd)
                current = os.stat(target, dir_fd=destination_dir, follow_symlinks=False)
                if (not os.path.samestat(current, created) or current.st_size != info.st_size or
                        stamp(os.stat(name, dir_fd=source_dir, follow_symlinks=False)) != expected):
                    raise ValueError('An item changed during copying. Refresh the folder.')
                os.unlink(name, dir_fd=source_dir)
            except Exception:
                if os.path.samestat(os.stat(target, dir_fd=destination_dir, follow_symlinks=False), created):
                    os.unlink(target, dir_fd=destination_dir)
                raise


def move_file(review, source, target, expected, folder_identity=None):
    if source == target:
        raise ValueError('The file is already in this folder.')
    with review.open_directory(source.parent) as origin, review.open_directory(target.parent) as destination:
        if folder_identity is not None and stamp(os.fstat(destination))[:2] != folder_identity:
            raise ValueError('The destination folder changed. Choose it again.')
        info = os.stat(source.name, dir_fd=origin, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or (expected is not None and stamp(info) != expected):
            raise ValueError('The file changed. Refresh before moving it.')
        try:
            rename_exclusive(origin, source.name, destination, target.name)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            copy_between_volumes(origin, source.name, destination, target.name, stamp(info))
        return stamp(os.stat(target.name, dir_fd=destination, follow_symlinks=False))


def copy_between_volumes(origin, name, destination, target, expected):
    staging = '.swipeclean-' + secrets.token_hex(16)
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=origin), 'rb') as source:
        if stamp(os.fstat(source.fileno())) != expected:
            raise ValueError('The file changed before it could be copied.')
        fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=destination)
        try:
            with os.fdopen(fd, 'wb') as output:
                checked(LIBC.fcopyfile(source.fileno(), output.fileno(), None, COPYFILE_ALL))
                os.fsync(output.fileno())
            if stamp(os.stat(name, dir_fd=origin, follow_symlinks=False)) != expected:
                raise ValueError('The file changed during the copy.')
            rename_exclusive(destination, staging, destination, target)
            try:
                os.unlink(name, dir_fd=origin)
            except OSError:
                os.unlink(target, dir_fd=destination)
                raise
        finally:
            try:
                os.unlink(staging, dir_fd=destination)
            except FileNotFoundError:
                pass


def move_empty_folder(review, source, target, expected):
    """Copy folder metadata and remove the source only if the OS still sees it as empty."""
    with review.open_directory(source.parent) as origin, review.open_directory(target.parent) as destination:
        if os.path.ismount(source):
            raise ValueError('A mounted volume cannot be removed.')
        return transfer_empty(origin, source.name, destination, target.name, expected)


def transfer_empty(origin, name, destination, target, expected):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    opened = os.open(name, flags, dir_fd=origin)
    try:
        if expected is None or stamp(os.fstat(opened))[:2] != expected[:2]:
            raise ValueError('Folder changed during removal.')
        if os.listdir(opened):
            raise ValueError('Only completely empty folders can be moved on this filesystem.')
        os.mkdir(target, 0o700, dir_fd=destination)
        try:
            backup = os.open(target, flags, dir_fd=destination)
            try:
                checked(LIBC.fcopyfile(opened, backup, None, COPYFILE_METADATA))
                result = stamp(os.fstat(backup))
            finally:
                os.close(backup)
            if stamp(os.stat(name, dir_fd=origin, follow_symlinks=False))[:2] != expected[:2]:
                raise ValueError('Folder changed during removal.')
            os.rmdir(name, dir_fd=origin)
        except Exception:
            os.rmdir(target, dir_fd=destination)
            raise
        return result
    finally:
        os.close(opened)
