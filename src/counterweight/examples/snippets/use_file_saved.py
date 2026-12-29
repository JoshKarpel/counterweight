"""
Hooks: use_file: when a file was saved

A file's size and when it was last saved, which change as soon as it's saved, without reading the file.
"""

import asyncio
import os
import shutil
from datetime import UTC
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from counterweight import app
from counterweight.components import component
from counterweight.controls import Suspend
from counterweight.elements import Div
from counterweight.elements import Text
from counterweight.events import InputEvent
from counterweight.events import InputResponse
from counterweight.events import KeyPressed
from counterweight.events import Receiver
from counterweight.hooks import FileStat
from counterweight.hooks import Ref
from counterweight.hooks import use_effect
from counterweight.hooks import use_file
from counterweight.hooks import use_focus
from counterweight.hooks import use_ref
from counterweight.styles.utilities import *

# --8<-- [start:example]


def describe(stat: FileStat | None) -> str:
    if stat is None:
        return "Not saved yet"
    saved = datetime.fromtimestamp(stat.mtime_ns // 1_000_000_000, UTC)
    return f"{stat.size:,} bytes, saved {saved:%Y-%m-%d %H:%M:%S} UTC"


@component
def saved_at(path: Path) -> Div:
    use_focus(auto_focus=True)
    stat = use_file(path)

    def on_input(event: InputEvent, _: Receiver) -> InputResponse:
        match event:
            case KeyPressed(key="e"):
                return Suspend.to_edit_file(path)
            case _:
                return None

    return Div(
        style=col | border | border_lightrounded | pad_x(1),
        on_input=on_input,
        children=(
            Text(content=f"{path.name} (e edits it)", style=text_color("amber", 400)),
            Text(content=describe(stat)),
        ),
    )


# --8<-- [end:example]

SAMPLE = """\
Buy more coffee.
Water the ferns.
"""

SAVED = datetime(2024, 3, 5, 14, 2, 7, tzinfo=UTC)


def sample_notes() -> Path:
    path = Path(mkdtemp()) / "notes.txt"
    path.write_text(SAMPLE)
    saved_ns = int(SAVED.timestamp()) * 1_000_000_000
    os.utime(path, ns=(saved_ns, saved_ns))
    return path


@component
def notes_file() -> Div:
    notes_path: Ref[Path] = use_ref(sample_notes)
    path = notes_path.current

    async def remove_when_unmounted() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            shutil.rmtree(path.parent)

    use_effect(remove_when_unmounted, deps=())

    return Div(style=col, children=(saved_at(path),))


ROOTS = (notes_file,)

# --8<-- [start:scenes]

from counterweight.examples.scenes import Still

STILLS = [Still("use-file-saved", notes_file(), (46, 4))]

# --8<-- [end:scenes]


if __name__ == "__main__":
    asyncio.run(app(notes_file()))
