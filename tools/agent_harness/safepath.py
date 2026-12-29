"""Safe read-only access to evidence files beneath one root."""
import os
import re
import stat

REPARSE_POINT = 0x400
_RESERVED = {"con", "prn", "aux", "nul"} | {"com%d" % i for i in range(1, 10)} | {"lpt%d" % i for i in range(1, 10)}
_CONTROL = re.compile(r"[\x00-\x1f]")


class PathRejected(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def split_relative(path):
    """Validate a bundle-supplied relative path and return its segments."""
    if not isinstance(path, str) or not path:
        raise PathRejected("PATH_NOT_ALLOWED", "empty or non-string path")
    if len(path) > 240:
        raise PathRejected("PATH_NOT_ALLOWED", "path too long")
    if _CONTROL.search(path):
        raise PathRejected("PATH_NOT_ALLOWED", "control character in path")
    if path[0] in "/\\" or ":" in path:
        raise PathRejected("PATH_NOT_ALLOWED", "absolute, drive, UNC, or stream path")
    segments = path.replace(chr(92), "/").split("/")
    for seg in segments:
        if seg in ("", ".", ".."):
            raise PathRejected("PATH_NOT_ALLOWED", "empty, '.' or '..' path segment")
        if seg.endswith((" ", ".")):
            raise PathRejected("PATH_NOT_ALLOWED", "segment ends with space or dot")
        if seg.split(".")[0].lower() in _RESERVED:
            raise PathRejected("PATH_NOT_ALLOWED", "reserved device name")
    return segments


def canonical_key(segments):
    return "/".join(segments).casefold()


def _is_link_like(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & REPARSE_POINT)


def read_evidence(root, path, max_bytes):
    """Return the file bytes. Raises PathRejected or FileNotFoundError.

    The caller hashes and parses the returned bytes (single read, no TOCTOU).
    """
    segments = split_relative(path)
    root_real = os.path.realpath(root)
    if not os.path.isdir(root_real):
        raise PathRejected("PATH_NOT_ALLOWED", "evidence root is not a directory")
    current = root_real
    for index, seg in enumerate(segments):
        current = os.path.join(current, seg)
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            raise
        except OSError as exc:
            raise PathRejected("PATH_NOT_ALLOWED", "cannot inspect path component: %s" % exc.__class__.__name__)
        if _is_link_like(st):
            raise PathRejected("PATH_NOT_ALLOWED", "symlink or reparse point in path")
        last = index == len(segments) - 1
        if last and not stat.S_ISREG(st.st_mode):
            raise PathRejected("EVIDENCE_NOT_REGULAR_FILE", "not a regular file")
        if not last and not stat.S_ISDIR(st.st_mode):
            raise PathRejected("PATH_NOT_ALLOWED", "intermediate component is not a directory")
    real = os.path.realpath(current)
    if os.path.normcase(os.path.commonpath([real, root_real])) != os.path.normcase(root_real):
        raise PathRejected("PATH_NOT_ALLOWED", "path escapes evidence root")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(current, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise PathRejected("EVIDENCE_NOT_REGULAR_FILE", "not a regular file")
        if st.st_size > max_bytes:
            raise PathRejected("EVIDENCE_TOO_LARGE", "file larger than %d bytes" % max_bytes)
        with os.fdopen(fd, "rb", closefd=False) as handle:
            data = handle.read(max_bytes + 1)
    finally:
        os.close(fd)
    if len(data) > max_bytes:
        raise PathRejected("EVIDENCE_TOO_LARGE", "file larger than %d bytes" % max_bytes)
    return data
