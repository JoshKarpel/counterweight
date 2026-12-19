"""
The hooks that give a component a file's contents and keep them current as the file changes,
the only hooks that touch the filesystem, and so the only part of `hooks` that imports watchfiles.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import aclosing
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import NoReturn

lazy from watchfiles import awatch

from counterweight.hooks._hooks import use_effect
from counterweight.hooks._hooks import use_state

REREAD_INTERVAL = timedelta(seconds=1)


def use_file_bytes(path: Path) -> bytes | None:
    """
    The contents of the file at `path`, kept current as it changes,
    so a component that shows a file, or a secret or setting read from one, always has the latest.
    See [Watching](../hooks/use_file.md#watching) for which changes it notices.

    Parameters:
        path: The file to read.
            A change to it reads the new file in that render.

    Returns:
        The file's bytes, read as the component mounts, so the first render has them,
            or `None` while there's no file at `path`.
            The component re-runs whenever they change.

    Raises:
        OSError: If the file exists but can't be read, such as when it's a directory or permission is denied,
            from the render that mounts the component, or from the app once it's mounted.
    """
    return use_file_contents(path, path.read_bytes, (path,))


def use_file_text(
    path: Path, encoding: str = "utf-8", errors: str = "strict", newline: str | None = None
) -> str | None:
    r"""
    The contents of the file at `path` as text, kept current as it changes,
    as [`use_file_bytes`][counterweight.hooks.use_file_bytes] keeps its bytes.

    Parameters:
        path: The file to read.
        encoding: How the file's bytes decode, as [`Path.read_text`][pathlib.Path.read_text] takes it.
        errors: What to do with bytes that don't decode, as `Path.read_text` takes it.
        newline: How line endings translate, as `Path.read_text` takes it:
            `None` turns `\r\n` and `\r` into `\n`.
            A change to any of these reads the file again in that render.

    Returns:
        The file's text, or `None` while there's no file at `path`.

    Raises:
        OSError: As `use_file_bytes` raises it.
        UnicodeDecodeError: If `errors` is `"strict"` and the file's bytes don't decode, when they're read.
    """
    return use_file_contents(
        path,
        lambda: path.read_text(encoding=encoding, errors=errors, newline=newline),
        (path, encoding, errors, newline),
    )


@dataclass(frozen=True, slots=True)
class Snapshot[T]:
    """A file's contents as last read, and the arguments, `source`, they were read for."""

    source: tuple[object, ...]
    contents: T | None


def use_file_contents[T](path: Path, read: Callable[[], T], source: tuple[object, ...]) -> T | None:
    """
    What `read` returns, read as the component mounts and again whenever `path` may have changed,
    for `source`, the hook's arguments, which `read` and `path` are made from.
    """

    def read_or_none() -> T | None:
        try:
            return read()
        except FileNotFoundError:
            return None

    snapshot, set_snapshot = use_state(lambda: Snapshot(source, read_or_none()))

    async def follow_file() -> None:
        await follow(path, read_or_none, lambda contents: set_snapshot(Snapshot(source, contents)))

    use_effect(follow_file, deps=source)

    # The arguments changed, and the effect that follows the new file hasn't read it yet.
    if snapshot.source != source:
        return read_or_none()

    return snapshot.contents


def watched_directories(path: Path) -> frozenset[Path]:
    """
    The directories where a change can change what's at `path`:
    its own, where an editor renames a new file over it or Kubernetes swaps the symlink a mounted secret reads through,
    and the one it resolves to through symlinks, where the file it links to is edited.
    Each is the nearest directory that exists, so a file whose directory is made later is still noticed.
    Watching `path` itself would miss all but an edit in place: its watch follows the file it found, not the name.
    """
    absolute = path.absolute()
    return frozenset({nearest_directory(absolute.parent), nearest_directory(absolute.resolve().parent)})


def nearest_directory(path: Path) -> Path:
    """`path`, or its nearest ancestor that's a directory; the root always is."""
    return next(directory for directory in (path, *path.parents) if directory.is_dir())


async def follow[T](
    path: Path,
    read: Callable[[], T],
    on_read: Callable[[T], object],
    reread: timedelta = REREAD_INTERVAL,
) -> NoReturn:
    """
    Passes `on_read` what `read` returns now, and again whenever something changes in the watched directories of `path`,
    or `reread` passes without a change, which catches what the filesystem doesn't report,
    such as a change in the moment before the watch starts, on a network filesystem,
    or in a directory the app can enter but not list, which it can't watch.
    """
    while True:
        watching = watched_directories(path)
        # Read right before the watch starts, with nothing awaited in between,
        # so only another process or thread can change the file between them, for `reread` to catch.
        on_read(read())
        async with aclosing(
            awatch(
                *watching,
                watch_filter=None,
                recursive=False,
                rust_timeout=reread // timedelta(milliseconds=1),
                yield_on_timeout=True,
                # Skips a directory it can't list, or one gone before the watch starts, rather than raising;
                # the next reread finds the directories again.
                ignore_permission_denied=True,
            )
        ) as changes:
            async for _ in changes:
                on_read(read())
                if watched_directories(path) != watching:
                    break
