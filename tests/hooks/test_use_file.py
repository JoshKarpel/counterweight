from __future__ import annotations

import errno
import os
import resource
from asyncio import Event
from asyncio import Queue
from asyncio import Task
from asyncio import create_task
from asyncio import wait_for
from collections.abc import AsyncIterator
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from functools import partial
from itertools import count
from pathlib import Path

import pytest

from counterweight._layout import NO_LAYOUTS
from counterweight._shadow import update_shadow
from counterweight._utils import cancel_tasks
from counterweight.components import component
from counterweight.elements import Text
from counterweight.hooks import FileStat
from counterweight.hooks import use_file
from counterweight.hooks import use_file_bytes
from counterweight.hooks import use_file_text
from counterweight.hooks._files import follow
from counterweight.hooks._files import is_off_the_way
from counterweight.hooks._files import read_or_none
from counterweight.hooks._files import set_on_changes
from counterweight.hooks._files import use_followed
from counterweight.hooks._files import watched_directories
from tests.rendering import TIMEOUT
from tests.rendering import effect_tasks
from tests.rendering import mounted
from tests.rendering import state_sets

# Long enough that a test only passes if the filesystem reported the change it waits for.
NEVER = timedelta(hours=1)


def reading(path: Path) -> Callable[[], bytes | None]:
    """Reads `path`'s bytes as `use_file_bytes` does."""
    return partial(read_or_none, Path.read_bytes, path)


@asynccontextmanager
async def following[T](
    path: Path,
    read: Callable[[], T],
    reread: timedelta = NEVER,
) -> AsyncIterator[Queue[T]]:
    """
    Follows `path` until the block ends, yielding a queue of what each read returns.
    The first read arrives once the watch has started, so a change made after it is one the watch sees.
    """
    reads: Queue[T] = Queue()
    task: Task[None] = create_task(follow(path, read, reads.put_nowait, reread=reread))
    try:
        yield reads
    finally:
        await cancel_tasks([task])


async def read_until[T](reads: Queue[T], expected: T) -> None:
    """Waits for a read of `expected`, skipping the reads before it, such as a change reported in several batches."""
    while (await wait_for(reads.get(), TIMEOUT)) != expected:
        pass


async def test_follow_reads_the_file_as_it_starts(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_bytes(b"first")

    async with following(path, reading(path)) as reads:
        assert await wait_for(reads.get(), TIMEOUT) == b"first"


async def test_follow_reads_edits_in_place(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_bytes(b"first")

    async with following(path, reading(path)) as reads:
        await read_until(reads, b"first")
        path.write_bytes(b"second")
        await read_until(reads, b"second")
        path.write_bytes(b"third")
        await read_until(reads, b"third")


async def test_follow_reads_each_new_file_renamed_over_it_as_an_editor_saves(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b"first")

    async with following(path, reading(path)) as reads:
        await read_until(reads, b"first")
        for contents in (b"second", b"third"):
            saved = tmp_path / "settings.toml.tmp"
            saved.write_bytes(contents)
            saved.rename(path)
            await read_until(reads, contents)


def swap_secret(mount: Path, version: int, contents: bytes) -> None:
    """Updates a secret as Kubernetes does: in a new directory, which the `..data` symlink is swapped to."""
    directory = mount / f"..{version}"
    directory.mkdir()
    (directory / "token").write_bytes(contents)
    (mount / "..data_tmp").symlink_to(directory.name)
    (mount / "..data_tmp").rename(mount / "..data")


async def test_follow_reads_each_update_of_a_secret_mounted_as_kubernetes_mounts_it(tmp_path: Path) -> None:
    swap_secret(tmp_path, 0, b"first")
    path = tmp_path / "token"
    path.symlink_to("..data/token")

    async with following(path, reading(path)) as reads:
        await read_until(reads, b"first")
        swap_secret(tmp_path, 1, b"second")
        await read_until(reads, b"second")
        swap_secret(tmp_path, 2, b"third")
        await read_until(reads, b"third")


async def test_follow_reads_edits_to_the_file_a_symlink_in_another_directory_links_to(tmp_path: Path) -> None:
    (tmp_path / "dotfiles").mkdir()
    (tmp_path / "config").mkdir()
    target = tmp_path / "dotfiles" / "settings.toml"
    target.write_bytes(b"first")
    path = tmp_path / "config" / "settings.toml"
    path.symlink_to(target)

    async with following(path, reading(path)) as reads:
        await read_until(reads, b"first")
        target.write_bytes(b"second")
        await read_until(reads, b"second")


async def test_follow_reads_edits_to_the_file_a_symlink_links_to_after_it_is_retargeted(tmp_path: Path) -> None:
    for directory in ("old", "new", "config"):
        (tmp_path / directory).mkdir()
    old = tmp_path / "old" / "settings.toml"
    old.write_bytes(b"first")
    new = tmp_path / "new" / "settings.toml"
    new.write_bytes(b"second")
    path = tmp_path / "config" / "settings.toml"
    path.symlink_to(old)

    async with following(path, reading(path)) as reads:
        await read_until(reads, b"first")
        path.unlink()
        path.symlink_to(new)
        await read_until(reads, b"second")
        new.write_bytes(b"third")
        await read_until(reads, b"third")


async def test_follow_reads_none_once_the_file_is_deleted(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_bytes(b"first")

    async with following(path, reading(path)) as reads:
        await read_until(reads, b"first")
        path.unlink()
        await read_until(reads, None)


async def test_follow_reads_a_file_made_later_in_a_directory_made_later(tmp_path: Path) -> None:
    path = tmp_path / "config" / "app" / "settings.toml"

    async with following(path, reading(path)) as reads:
        await read_until(reads, None)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"made")
        await read_until(reads, b"made")


async def test_follow_reads_again_after_reread_passes_without_a_change(tmp_path: Path) -> None:
    reads_so_far = count()

    async with following(tmp_path / "token", lambda: next(reads_so_far), reread=timedelta(milliseconds=10)) as reads:
        # Waits past the first read, 0, so read_until skips a read on every run,
        # not only when a change happens to arrive in several batches.
        await read_until(reads, 1)


async def test_follow_rereads_a_file_in_a_directory_it_can_enter_but_not_list(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    path = locked / "token"
    path.write_bytes(b"first")
    locked.chmod(0o311)

    try:
        async with following(path, reading(path), reread=timedelta(milliseconds=10)) as reads:
            await read_until(reads, b"first")
            path.write_bytes(b"second")
            await read_until(reads, b"second")
    finally:
        locked.chmod(0o755)


async def test_follow_reads_edits_to_a_file_git_ignores(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".gitignore").write_text("settings.toml\n")
    path = tmp_path / "settings.toml"
    path.write_bytes(b"first")

    async with following(path, reading(path)) as reads:
        await read_until(reads, b"first")
        path.write_bytes(b"second")
        await read_until(reads, b"second")


async def test_follow_raises_an_error_that_keeps_the_watch_from_starting(tmp_path: Path) -> None:
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    # The watch can't list the directory without opening it, and no new file descriptor fits under this limit.
    resource.setrlimit(resource.RLIMIT_NOFILE, (0, hard))

    try:
        with pytest.raises(OSError, match=os.strerror(errno.EMFILE)):
            await wait_for(
                follow(tmp_path / "token", lambda: None, lambda _: None, reread=timedelta(milliseconds=10)), TIMEOUT
            )
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


async def test_watching_a_directory_it_cannot_list_returns_to_be_tried_again(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o311)

    try:
        await wait_for(set_on_changes(Event(), locked / "token", frozenset({locked})), TIMEOUT)
    finally:
        locked.chmod(0o755)


async def test_watching_a_directory_that_is_gone_returns_to_be_tried_again(tmp_path: Path) -> None:
    gone = tmp_path / "gone"

    await wait_for(set_on_changes(Event(), gone / "token", frozenset({gone})), TIMEOUT)


def test_only_directories_that_are_not_on_the_way_to_a_file_are_left_out_of_its_watch(tmp_path: Path) -> None:
    (tmp_path / "dotfiles").mkdir()
    (tmp_path / "config").mkdir()
    path = tmp_path / "config" / "settings.toml"
    path.symlink_to(tmp_path / "dotfiles" / "settings.toml")

    assert not is_off_the_way(path, tmp_path / "config", is_dir=True)
    assert not is_off_the_way(path, tmp_path / "dotfiles", is_dir=True)
    assert is_off_the_way(path, tmp_path / "projects", is_dir=True)
    assert is_off_the_way(path, tmp_path / "config" / "themes", is_dir=True)
    assert not is_off_the_way(path, tmp_path / "config" / "keys.toml", is_dir=False)


def test_directories_on_the_way_to_a_relative_path_are_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    assert not is_off_the_way(Path("config/settings.toml"), tmp_path / "config", is_dir=True)


def test_watched_directories_of_a_file_are_its_directory(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_bytes(b"first")

    assert watched_directories(path) == {tmp_path}


def test_watched_directories_of_a_relative_path_are_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    assert watched_directories(Path("token")) == {tmp_path}


def test_watched_directories_of_a_symlink_include_the_directory_of_what_it_links_to(tmp_path: Path) -> None:
    (tmp_path / "dotfiles").mkdir()
    (tmp_path / "config").mkdir()
    path = tmp_path / "config" / "settings.toml"
    path.symlink_to(tmp_path / "dotfiles" / "settings.toml")

    assert watched_directories(path) == {tmp_path / "config", tmp_path / "dotfiles"}


def test_watched_directories_of_a_file_in_a_missing_directory_are_its_nearest_existing_one(tmp_path: Path) -> None:
    assert watched_directories(tmp_path / "config" / "app" / "settings.toml") == {tmp_path}


@component
def bytes_reader(path: Path, reads: list[bytes | None]) -> Text:
    reads.append(use_file_bytes(path))
    return Text(content="")


async def test_use_file_bytes_has_the_contents_on_the_first_render(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_bytes(b"\x00secret")
    reads: list[bytes | None] = []

    async with mounted() as m:
        await m.render(bytes_reader(path, reads))

    assert reads[0] == b"\x00secret"


@component
def hook_reader(hook: Callable[[Path], object], path: Path, reads: list[object]) -> Text:
    reads.append(hook(path))
    return Text(content="")


@pytest.mark.parametrize("hook", [use_file, use_file_bytes, use_file_text])
async def test_each_hook_is_none_while_there_is_no_file(tmp_path: Path, hook: Callable[[Path], object]) -> None:
    reads: list[object] = []

    async with mounted() as m:
        await m.render(hook_reader(hook, tmp_path / "token", reads))

    assert reads == [None]


async def test_use_file_bytes_re_renders_with_the_files_new_contents(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_bytes(b"first")
    reads: list[bytes | None] = []

    async with mounted() as m:
        await m.render(bytes_reader(path, reads))
        path.write_bytes(b"second")
        await m.wait_until(lambda: reads[-1] == b"second")


async def test_use_file_bytes_reads_a_new_path_in_the_render_that_passes_it(tmp_path: Path) -> None:
    first = tmp_path / "first"
    first.write_bytes(b"first")
    second = tmp_path / "second"
    second.write_bytes(b"second")
    reads: list[bytes | None] = []

    async with mounted() as m:
        await m.render(bytes_reader(first, reads))
        await m.render(bytes_reader(second, reads))

    assert reads == [b"first", b"second"]


async def test_use_file_takes_the_status_of_a_new_path_in_the_render_that_passes_it(tmp_path: Path) -> None:
    first = tmp_path / "first"
    first.write_bytes(b"first")
    second = tmp_path / "second"
    second.write_bytes(b"second")
    reads: list[object] = []

    async with mounted() as m:
        await m.render(hook_reader(use_file, first, reads))
        await m.render(hook_reader(use_file, second, reads))

    assert reads == [FileStat.of(first), FileStat.of(second)]


async def test_a_change_to_the_file_leaves_the_same_effect_following_it(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_bytes(b"first")
    reads: list[bytes | None] = []

    async with mounted() as m:
        await m.render(bytes_reader(path, reads))
        assert m.tree is not None
        following_first = effect_tasks(m.tree)
        path.write_bytes(b"second")
        await m.wait_until(lambda: reads[-1] == b"second")

        assert effect_tasks(m.tree) == following_first


@component
def counting_reader(path: Path, read: Callable[[Path], int], reads: list[int | None]) -> Text:
    reads.append(use_followed(path, read, (path,)))
    return Text(content="")


async def test_a_render_with_the_same_arguments_returns_the_last_read_without_reading_again(tmp_path: Path) -> None:
    reads_so_far = count()
    reads: list[int | None] = []

    async with mounted() as m:
        await m.render(counting_reader(tmp_path / "token", lambda _: next(reads_so_far), reads))
        await m.wait_until(lambda: len(reads) == 2)

    assert reads == [0, 1]


async def test_use_file_bytes_follows_a_new_path(tmp_path: Path) -> None:
    first = tmp_path / "first"
    first.write_bytes(b"first")
    second = tmp_path / "second"
    second.write_bytes(b"second")
    reads: list[bytes | None] = []

    async with mounted() as m:
        await m.render(bytes_reader(first, reads))
        await m.render(bytes_reader(second, reads))
        second.write_bytes(b"third")
        await m.wait_until(lambda: reads[-1] == b"third")


def test_use_file_bytes_raises_for_a_file_it_cannot_read(tmp_path: Path) -> None:
    with state_sets(), pytest.raises(IsADirectoryError):
        update_shadow(bytes_reader(tmp_path, []), None, NO_LAYOUTS)


@component
def text_reader(path: Path, reads: list[str | None], encoding: str = "utf-8", errors: str = "strict") -> Text:
    reads.append(use_file_text(path, encoding=encoding, errors=errors))
    return Text(content="")


async def test_use_file_text_decodes_the_file_and_translates_its_line_endings(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b'theme = "caf\xc3\xa9"\r\nfont_size = 14\r\n')
    reads: list[str | None] = []

    async with mounted() as m:
        await m.render(text_reader(path, reads))

    assert reads[0] == 'theme = "caf\u00e9"\nfont_size = 14\n'


@component
def default_text_reader(path: Path, reads: list[str | None]) -> Text:
    reads.append(use_file_text(path))
    return Text(content="")


async def test_use_file_text_decodes_utf_8_by_default(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b'theme = "caf\xc3\xa9"\n')
    reads: list[str | None] = []

    async with mounted() as m:
        await m.render(default_text_reader(path, reads))

    assert reads[0] == 'theme = "caf\u00e9"\n'


def test_use_file_text_raises_for_bytes_that_do_not_decode_by_default(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b'theme = "caf\xe9"\n')

    with state_sets(), pytest.raises(UnicodeDecodeError):
        update_shadow(default_text_reader(path, []), None, NO_LAYOUTS)


@component
def untranslated_text_reader(path: Path, reads: list[str | None]) -> Text:
    reads.append(use_file_text(path, newline=""))
    return Text(content="")


async def test_use_file_text_translates_line_endings_as_the_newline_it_is_given_says(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b"font_size = 14\r\n")
    reads: list[str | None] = []

    async with mounted() as m:
        await m.render(untranslated_text_reader(path, reads))

    assert reads[0] == "font_size = 14\r\n"


async def test_use_file_text_decodes_with_the_encoding_it_is_given(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b'theme = "caf\xe9"\n')
    reads: list[str | None] = []

    async with mounted() as m:
        await m.render(text_reader(path, reads, encoding="latin-1"))

    assert reads[0] == 'theme = "caf\u00e9"\n'


async def test_use_file_text_re_renders_with_the_files_new_text(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text('theme = "dusk"\n')
    reads: list[str | None] = []

    async with mounted() as m:
        await m.render(text_reader(path, reads))
        path.write_text('theme = "dawn"\n')
        await m.wait_until(lambda: reads[-1] == 'theme = "dawn"\n')


async def test_use_file_text_replaces_bytes_that_do_not_decode_when_told_to(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b'theme = "caf\xe9"\n')
    reads: list[str | None] = []

    async with mounted() as m:
        await m.render(text_reader(path, reads, errors="replace"))

    assert reads[0] == 'theme = "caf\ufffd"\n'


async def test_use_file_text_reads_again_in_the_render_that_passes_a_new_encoding(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b'theme = "caf\xe9"\n')
    reads: list[str | None] = []

    async with mounted() as m:
        await m.render(text_reader(path, reads, errors="replace"))
        await m.render(text_reader(path, reads, encoding="latin-1", errors="replace"))

    assert reads == ['theme = "caf\ufffd"\n', 'theme = "caf\u00e9"\n']


def test_use_file_text_raises_for_bytes_that_do_not_decode(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_bytes(b'theme = "caf\xe9"\n')

    with state_sets(), pytest.raises(UnicodeDecodeError):
        update_shadow(text_reader(path, []), None, NO_LAYOUTS)


@component
def stat_reader(path: Path, reads: list[FileStat | None]) -> Text:
    reads.append(use_file(path))
    return Text(content="")


# A time with nanoseconds in it, in 2023.
SAVED_NS = 1_700_000_000_123_456_789


async def test_use_file_has_the_status_on_the_first_render(tmp_path: Path) -> None:
    path = tmp_path / "access.log"
    path.write_bytes(b"GET /health 200\n")
    reads: list[FileStat | None] = []

    async with mounted() as m:
        await m.render(stat_reader(path, reads))

    assert reads[0] == FileStat.of(path)


async def test_use_file_re_renders_with_the_status_of_the_changed_file(tmp_path: Path) -> None:
    path = tmp_path / "access.log"
    path.write_bytes(b"GET /health 200\n")
    reads: list[FileStat | None] = []

    async with mounted() as m:
        await m.render(stat_reader(path, reads))
        with path.open("ab") as log:
            log.write(b"GET /items 200\n")
        await m.wait_until(lambda: reads[-1] is not None and reads[-1].size == 31)


def test_use_file_raises_for_a_path_through_a_file(tmp_path: Path) -> None:
    (tmp_path / "access.log").write_bytes(b"")

    with state_sets(), pytest.raises(NotADirectoryError):
        update_shadow(stat_reader(tmp_path / "access.log" / "nested", []), None, NO_LAYOUTS)


def test_file_stats_keep_the_nanoseconds_of_the_files_times(tmp_path: Path) -> None:
    path = tmp_path / "access.log"
    path.write_bytes(b"first")
    os.utime(path, ns=(SAVED_NS, SAVED_NS))

    stat = FileStat.of(path)

    assert (stat.mtime_ns, stat.ctime_ns) == (SAVED_NS, path.stat().st_ctime_ns)


def test_file_stats_say_which_file_a_path_names(tmp_path: Path) -> None:
    path = tmp_path / "access.log"
    path.write_bytes(b"first")

    stat = FileStat.of(path)

    assert (stat.dev, stat.ino) == (path.stat().st_dev, path.stat().st_ino)


def test_file_stats_are_equal_after_the_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "access.log"
    path.write_bytes(b"first")
    # An access time before the modification time, which even relatime updates on the next read.
    os.utime(path, ns=(SAVED_NS - 10_000_000_000, SAVED_NS))
    before = FileStat.of(path)

    path.read_bytes()

    assert FileStat.of(path) == before


def test_the_kubernetes_swap_leaves_the_secret_reading_the_new_contents(tmp_path: Path) -> None:
    swap_secret(tmp_path, 0, b"first")
    (tmp_path / "token").symlink_to("..data/token")
    swap_secret(tmp_path, 1, b"second")

    assert (tmp_path / "token").read_bytes() == b"second"
    assert (tmp_path / "..data").readlink() == Path("..1")
