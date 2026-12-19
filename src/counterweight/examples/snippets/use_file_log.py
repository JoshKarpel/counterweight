"""
Hooks: use_file: the end of a growing log

The last lines of a log file, read again each time it grows, without reading the whole file.
"""

import asyncio
import shutil
from os import SEEK_END
from pathlib import Path
from tempfile import mkdtemp

from counterweight import app
from counterweight.components import component
from counterweight.elements import Div
from counterweight.elements import Text
from counterweight.events import InputEvent
from counterweight.events import InputResponse
from counterweight.events import KeyPressed
from counterweight.events import Receiver
from counterweight.hooks import Ref
from counterweight.hooks import use_effect
from counterweight.hooks import use_file
from counterweight.hooks import use_focus
from counterweight.hooks import use_ref
from counterweight.hooks import use_state
from counterweight.styles.utilities import *

# --8<-- [start:example]

TAIL_BYTES = 64 * 1024
NO_LINES: tuple[str, ...] = ()


def last_lines(path: Path, count: int) -> tuple[str, ...]:
    try:
        with path.open("rb") as file:
            start = max(0, file.seek(0, SEEK_END) - TAIL_BYTES)
            file.seek(start)
            lines = file.read().decode(errors="replace").splitlines()
    except FileNotFoundError:
        return NO_LINES
    # A tail that starts partway through the file starts partway through a line.
    return tuple((lines if start == 0 else lines[1:])[-count:])


@component
def log_tail(path: Path, count: int) -> Div:
    stat = use_file(path)
    lines, set_lines = use_state(NO_LINES)

    async def read_tail() -> None:
        set_lines(last_lines(path, count))

    # Reads the end of the file again each time it changes, outside of rendering.
    use_effect(read_tail, deps=(path, count, stat))

    return Div(
        style=col | border | border_lightrounded | pad_x(1),
        children=(
            Text(
                content=f"{path.name}, {stat.size} bytes" if stat else f"Waiting for {path.name}",
                style=text_color("amber", 400),
            ),
            *(Text(content=line) for line in lines),
        ),
    )


# --8<-- [end:example]

SAMPLE = """\
GET /health 200
GET /items 200
POST /items 201
GET /items/7 200
GET /items/8 404
GET /health 200
"""


def sample_log() -> Path:
    path = Path(mkdtemp()) / "access.log"
    path.write_text(SAMPLE)
    return path


@component
def growing_log() -> Div:
    use_focus(auto_focus=True)
    log_path: Ref[Path] = use_ref(sample_log)
    path = log_path.current

    async def remove_when_unmounted() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            shutil.rmtree(path.parent)

    use_effect(remove_when_unmounted, deps=())

    def on_input(event: InputEvent, _: Receiver) -> InputResponse:
        match event:
            case KeyPressed(key="a"):
                with path.open("a") as log:
                    log.write("GET /items/9 200\n")
                return None
            case _:
                return None

    return Div(
        style=col,
        on_input=on_input,
        children=(log_tail(path, 4), Text(content="a appends a request")),
    )


ROOTS = (growing_log,)

# --8<-- [start:scenes]

from counterweight.autopilot import showing
from counterweight.examples.scenes import Still

STILLS = [Still("use-file-log", growing_log(), (32, 7), (showing("GET /items/8 404"),))]

# --8<-- [end:scenes]


if __name__ == "__main__":
    asyncio.run(app(growing_log()))
