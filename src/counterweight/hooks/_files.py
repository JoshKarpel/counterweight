"""
The hooks that keep what a component knows of a file current as the file changes,
the only hooks that touch the filesystem, and so the only part of `hooks` that imports without-watch.
"""

from __future__ import annotations

from asyncio import Event
from asyncio import create_task
from asyncio import timeout
from collections.abc import Callable
from contextlib import aclosing
from contextlib import suppress
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import NoReturn

lazy from without_watch import watch

from counterweight._utils import cancel_tasks
from counterweight.hooks._hooks import use_effect
from counterweight.hooks._hooks import use_state

REREAD_INTERVAL = timedelta(seconds=1)


def use_file(path: Path) -> FileStat | None:
    """
    The status of the file at `path`, kept current as it changes,
    for a component that shows when a file was saved or how large it is,
    or that acts on each change in an effect whose deps hold it,
    such as reloading a certificate from the file.
    [`use_file_bytes`][counterweight.hooks.use_file_bytes] reads the whole file instead.
    See [Watching](../hooks/use_file.md#watching) for which changes it notices.

    Parameters:
        path: The file to follow.
            A change to it takes the new file's status in that render.

    Returns:
        The file's status, taken as the component mounts, so the first render has it,
            or `None` while there's no file at `path`.
            The component re-runs whenever it changes.

    Raises:
        OSError: If the file's status can't be taken, such as when part of `path` is a file rather than a directory,
            from the render that mounts the component, or from the app once it's mounted.
    """
    return use_followed(path, FileStat.of, (path,))


def use_file_bytes(path: Path) -> bytes | None:
    """
    The contents of the file at `path`, kept current as it changes,
    so a component that shows a file, or a secret or setting read from one, always has the latest.
    It returns bytes, so the component decodes and parses them as it chooses,
    and decides what to show when they don't decode or parse.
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
    return use_followed(path, Path.read_bytes, (path,))


def use_file_text(
    path: Path, encoding: str = "utf-8", errors: str = "strict", newline: str | None = None
) -> str | None:
    r"""
    The contents of the file at `path` as text, read with [`Path.read_text`][pathlib.Path.read_text]
    and kept current as it changes, as [`use_file_bytes`][counterweight.hooks.use_file_bytes] keeps its bytes.
    Use it for files whose writers replace them whole, by renaming a new file over the old one,
    since a write made in place can be read halfway, partway through a character.
    See [Reading](../hooks/use_file.md#reading).

    Parameters:
        path: The file to read.
        encoding: How the file's bytes decode, as `Path.read_text` takes it.
        errors: What to do with bytes that don't decode, as `Path.read_text` takes it,
            such as `"replace"` to show them as `\ufffd` rather than raise.
        newline: How line endings translate, as `Path.read_text` takes it:
            `None` turns `\r\n` and `\r` into `\n`.
            A change to any of these reads the file again in that render.

    Returns:
        The file's text, or `None` while there's no file at `path`.
            The component re-runs whenever it changes.

    Raises:
        OSError: As `use_file_bytes` raises it.
        UnicodeDecodeError: If `errors` is `"strict"` and the file's bytes don't decode, when they're read,
            from the render that mounts the component, or from the app once it's mounted.
    """
    return use_followed(
        path,
        partial(Path.read_text, encoding=encoding, errors=errors, newline=newline),
        (path, encoding, errors, newline),
    )


@dataclass(frozen=True, slots=True)
class FileStat:
    """
    What [`use_file`][counterweight.hooks.use_file] knows of a file:
    the fields of its [`os.stat_result`][os.stat_result] that change when it does.
    Two are equal only when every field is, to the nanosecond,
    where two `os.stat_result`s compare their times in whole seconds and include when the file was last read.
    """

    dev: int
    """The device the file is on."""

    ino: int
    """The file's inode number, which changes when a new file is renamed over it."""

    size: int
    """The file's size, in bytes."""

    mtime_ns: int
    """When the file's contents last changed, in nanoseconds since the epoch."""

    ctime_ns: int
    """
    When the file's contents or metadata last changed, in nanoseconds since the epoch,
    which also changes when a write sets the modification time back.
    """

    @classmethod
    def of(cls, path: Path) -> FileStat:
        """The status of the file at `path`, following symlinks."""
        status = path.stat()
        return cls(
            dev=status.st_dev,
            ino=status.st_ino,
            size=status.st_size,
            mtime_ns=status.st_mtime_ns,
            ctime_ns=status.st_ctime_ns,
        )


@dataclass(frozen=True, slots=True)
class Snapshot[T]:
    """What a hook last read of a file, and the arguments, `source`, it read it for."""

    source: tuple[object, ...]
    value: T | None


def use_followed[T](path: Path, read: Callable[[Path], T], source: tuple[object, ...]) -> T | None:
    """
    What `read` returns for `path`, read as the component mounts and again whenever the file may have changed,
    or `None` while there's no file at `path`.
    `source` is the hook's arguments, which `read` is made from, so a change to it starts following anew.
    """
    read_path = partial(read_or_none, read, path)
    snapshot, set_snapshot = use_state(lambda: Snapshot(source, read_path()))

    async def follow_file() -> None:
        await follow(path, read_path, lambda value: set_snapshot(Snapshot(source, value)))

    use_effect(follow_file, deps=source)

    # The arguments changed, and the effect that follows the file for them hasn't read it yet.
    if snapshot.source != source:
        return read_path()

    return snapshot.value


def read_or_none[T](read: Callable[[Path], T], path: Path) -> T | None:
    """What `read` returns for `path`, or `None` while there's no file there, which isn't an error for these hooks."""
    try:
        return read(path)
    except FileNotFoundError:
        return None


def watched_directories(path: Path) -> frozenset[Path]:
    """
    The directories where a change can change what's at `path`:
    its own, where an editor renames a new file over it or Kubernetes swaps the symlink a mounted secret reads through,
    and the one it resolves to through symlinks, where the file it links to is edited.
    Each is the nearest directory that exists, so a file whose directory is made later is still noticed.
    Watching `path` itself would miss a Kubernetes swap, which leaves the symlink at `path` as it was,
    and couldn't start until there's a file there.
    """
    absolute = path.absolute()
    return frozenset({nearest_directory(absolute.parent), nearest_directory(absolute.resolve().parent)})


def nearest_directory(path: Path) -> Path:
    """`path`, or its nearest ancestor that's a directory; the root always is."""
    return next(directory for directory in (path, *path.parents) if directory.is_dir())


def is_off_the_way(path: Path, candidate: Path, is_dir: bool) -> bool:
    """
    Whether to leave `candidate` out of the watch for `path`: any directory that isn't on the way to it.
    `watch` walks whatever isn't left out, so without this, following a file in the home directory
    would walk and watch everything under it.
    A directory on the way to `path` is kept, so making one that was missing is a change.
    """
    absolute = path.absolute()
    return is_dir and candidate not in absolute.parents and candidate not in absolute.resolve().parents


async def follow[T](
    path: Path,
    read: Callable[[], T],
    on_read: Callable[[T], object],
    reread: timedelta = REREAD_INTERVAL,
) -> NoReturn:
    """
    Passes `on_read` what `read` returns once it's watching the directories of `path`,
    and again whenever something changes in them,
    or `reread` passes without a change, which catches what the filesystem doesn't report,
    such as a change on a network filesystem, or in a directory the app can enter but not list, which it can't watch.
    """
    while True:
        watching = watched_directories(path)
        changed = Event()
        # A task of its own, so that `reread` passing leaves the watch running, where a timeout around it would end it.
        watcher = create_task(set_on_changes(changed, path, watching))
        try:
            while not watcher.done() and watched_directories(path) == watching:
                with suppress(TimeoutError):
                    async with timeout(reread.total_seconds()):
                        await changed.wait()
                changed.clear()
                on_read(read())
            if watcher.done():
                watcher.result()
        finally:
            await cancel_tasks([watcher])


async def set_on_changes(changed: Event, path: Path, directories: frozenset[Path]) -> None:
    """
    Sets `changed` once the watch on `directories` starts, and after each change in them that could change `path`.
    Returns if it can't list one of them, or one is gone, which leaves `path` to be reread until it can.
    """
    # Its own prune, since the default leaves out whatever git ignores, which settings and secrets often are.
    batches = watch(*directories, prune=partial(is_off_the_way, path))
    with suppress(FileNotFoundError, PermissionError):
        async with aclosing(batches):
            async for _ in batches:
                changed.set()
