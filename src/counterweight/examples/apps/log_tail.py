"""
Log tail

A log file's last lines, which follow it as it's written to, as `tail -f` does.

The app follows the file with `use_file`, and each time it changes reads only what was written since its last read,
starting again from the file's end when it's truncated or replaced, as log rotation does.
It scrolls with the arrows, PageUp, PageDown, Home and End, and the wheel,
and sticks to the end, so new lines stay in view until you scroll up.
Give it a file to follow (`python -m counterweight.examples.apps.log_tail <path>`),
or leave it to write a web server's access log of its own, a few requests a second.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from datetime import timedelta
from pathlib import Path
from tempfile import mkdtemp

from counterweight import app
from counterweight.components import component
from counterweight.elements import Div
from counterweight.elements import Text
from counterweight.hooks import Ref
from counterweight.hooks import get_state
from counterweight.hooks import use_clock
from counterweight.hooks import use_effect
from counterweight.hooks import use_file
from counterweight.hooks import use_ref
from counterweight.hooks import use_state
from counterweight.styles.utilities import *
from counterweight.widgets import scroll_area

KEPT_LINES = 1000
"""How many of the file's last lines the app keeps."""

TAIL_BYTES = 64 * 1024
"""How far from the end of the file the app starts reading, which holds more than enough lines to fill the screen."""


@dataclass(frozen=True, slots=True)
class Tail:
    """The end of a file, as far as the app has read it."""

    ino: int | None
    """The inode of the file it was read from, which changes when a new file is renamed over it."""

    offset: int
    """How far into the file it has read."""

    lines: tuple[str, ...]
    """The last complete lines it read, up to `KEPT_LINES` of them."""

    partial: bytes
    """The start of a line that's still being written, which joins the next read."""

    mid_line: bool
    """Whether the read started partway through a line, whose start it never saw."""

    @classmethod
    def at_end(cls, ino: int, size: int) -> Tail:
        """Nothing read yet of the file `ino`, starting `TAIL_BYTES` from its end, at `size`."""
        offset = max(0, size - TAIL_BYTES)
        return cls(ino=ino, offset=offset, lines=(), partial=b"", mid_line=offset > 0)

    def extended(self, written: bytes) -> Tail:
        """This tail after reading `written`, the next bytes of the file, which may end partway through a line."""
        *complete, partial = (self.partial + written).split(b"\n")
        if self.mid_line:
            if not complete:
                return Tail(
                    ino=self.ino, offset=self.offset + len(written), lines=self.lines, partial=b"", mid_line=True
                )
            complete = complete[1:]
        return Tail(
            ino=self.ino,
            offset=self.offset + len(written),
            lines=(*self.lines, *(line.decode(errors="replace") for line in complete))[-KEPT_LINES:],
            partial=partial,
            mid_line=False,
        )


NOTHING_READ = Tail(ino=None, offset=0, lines=(), partial=b"", mid_line=False)


def read_tail(path: Path, tail: Tail) -> Tail:
    """
    `tail` extended by what's been written to the file at `path` since it was read,
    or the file's end, read afresh, if it's a different file, was truncated,
    or has grown by more than `TAIL_BYTES`, which the lines it already has would scroll away anyway.
    """
    try:
        with path.open("rb") as file:
            # The file just opened, which may not be the one use_file took the status of.
            status = os.fstat(file.fileno())
            if status.st_ino != tail.ino or not tail.offset <= status.st_size <= tail.offset + TAIL_BYTES:
                tail = Tail.at_end(status.st_ino, status.st_size)
            file.seek(tail.offset)
            return tail.extended(file.read(status.st_size - tail.offset))
    except FileNotFoundError:
        return NOTHING_READ


@component
def log_tail(path: Path) -> Div:
    """The last lines of the file at `path`, which follow it as it's written to."""
    stat = use_file(path)
    tail, set_tail = use_state(NOTHING_READ)

    async def read_written() -> None:
        set_tail(read_tail(path, get_state(set_tail)))

    use_effect(read_written, deps=(path, stat))

    return Div(
        style=col | full,
        children=(
            Text(
                content=f"{path.name}, {stat.size:,} bytes" if stat else f"Waiting for {path.name}",
                style=text_color("amber", 400) | pad_x(1),
            ),
            scroll_area(
                children=(Text(content="\n".join(tail.lines)),),
                stick_to_end=True,
                auto_focus=True,
                style=fill(1),
            ),
        ),
    )


REQUESTS = (
    "GET /health 200",
    "GET /items 200",
    "POST /items 201",
    "GET /items/7 200",
    "GET /static/app.js 304",
    "GET /items/8 404",
    "DELETE /items/7 204",
    "POST /login 500",
)

WRITE_INTERVAL = timedelta(milliseconds=250)
"""How often the app's own log gets a request, unless `root` is given another interval."""

BACKLOG = 40
"""How many requests the app's own log starts with."""


def request(number: int, at: datetime) -> str:
    """The line the app's own log gets for its `number`th request, made `at`."""
    return f"{at:%H:%M:%S}.{at.microsecond // 1000:03} {REQUESTS[number * 3 % len(REQUESTS)]}\n"


def access_log(now: datetime) -> Path:
    """A new access log, with `BACKLOG` requests in it, made in the moments before `now`."""
    path = Path(mkdtemp()) / "access.log"
    path.write_text("".join(request(n, now - (BACKLOG - n) * WRITE_INTERVAL) for n in range(BACKLOG)))
    return path


@component
def writing_log(write_interval: timedelta) -> Div:
    """A tail of the app's own access log, which gets a request as it mounts and each `write_interval` after."""
    tick = use_clock(write_interval)
    log_path: Ref[Path] = use_ref(lambda: access_log(tick.now))
    requests = use_ref(BACKLOG)
    path = log_path.current

    async def write_request() -> None:
        with path.open("a") as log:
            log.write(request(requests.current, tick.now))
        requests.current += 1

    use_effect(write_request, deps=(tick,))

    async def remove_when_unmounted() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            shutil.rmtree(path.parent)

    use_effect(remove_when_unmounted, deps=())

    return Div(style=full, children=(log_tail(path),))


@component
def root(path: Path | None = None, write_interval: timedelta = WRITE_INTERVAL) -> Div:
    """A tail of the file at `path`, or of an access log the app writes itself, a request each `write_interval`."""
    return Div(style=full, children=(writing_log(write_interval) if path is None else log_tail(path),))


# --8<-- [start:scenes]

from counterweight.autopilot import showing
from counterweight.examples.scenes import SCENE_TIME
from counterweight.examples.scenes import Still

# The clock runs in real time while the scene waits for the watch to see a write,
# so a scene that waits more than once would write requests at times that differ from run to run;
# with an hour between writes, the only write is the one as the log mounts.
STILLS = [
    Still(
        "log-tail",
        root(write_interval=timedelta(hours=1)),
        (60, 12),
        steps=[showing(request(BACKLOG, SCENE_TIME).rstrip())],
    )
]

# --8<-- [end:scenes]


if __name__ == "__main__":
    asyncio.run(app(root(Path(sys.argv[1]) if len(sys.argv) > 1 else None)))
