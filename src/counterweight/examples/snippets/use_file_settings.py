"""
Hooks: use_file: a settings file

Settings read from a TOML file, which show each change to it as soon as it's saved, in your editor or anywhere else.
"""

import asyncio
import json
import shutil
import tomllib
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
from counterweight.hooks import Ref
from counterweight.hooks import use_effect
from counterweight.hooks import use_file_bytes
from counterweight.hooks import use_focus
from counterweight.hooks import use_memo
from counterweight.hooks import use_ref
from counterweight.styles.utilities import *

# --8<-- [start:example]


def describe(contents: bytes | None) -> tuple[str, ...]:
    if contents is None:
        return ("No settings yet",)
    try:
        parsed = tomllib.loads(contents.decode())
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        return (f"Can't read the settings: {error}",)
    return tuple(f"{key} = {json.dumps(value, default=str)}" for key, value in parsed.items())


@component
def settings(path: Path) -> Div:
    use_focus(auto_focus=True)
    contents = use_file_bytes(path)
    lines = use_memo(lambda: describe(contents), deps=(contents,))

    def on_input(event: InputEvent, _: Receiver) -> InputResponse:
        match event:
            case KeyPressed(key="e"):
                # No need to read the file again when the editor exits: each save already showed up.
                return Suspend.to_edit_file(path)
            case _:
                return None

    return Div(
        style=col | border | border_lightrounded | pad_x(1),
        on_input=on_input,
        children=(
            Text(content=f"{path.name} (e edits it)", style=text_color("amber", 400)),
            *(Text(content=line) for line in lines),
        ),
    )


# --8<-- [end:example]

SAMPLE = """\
theme = "dusk"
font_size = 14
autosave = true
"""


def sample_settings() -> Path:
    path = Path(mkdtemp()) / "settings.toml"
    path.write_text(SAMPLE)
    return path


@component
def settings_file() -> Div:
    settings_path: Ref[Path] = use_ref(sample_settings)
    path = settings_path.current

    async def remove_when_unmounted() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            shutil.rmtree(path.parent)

    use_effect(remove_when_unmounted, deps=())

    return Div(style=col, children=(settings(path),))


ROOTS = (settings_file,)

# --8<-- [start:scenes]

from counterweight.examples.scenes import Still

STILLS = [Still("use-file-settings", settings_file(), (36, 6))]

# --8<-- [end:scenes]


if __name__ == "__main__":
    asyncio.run(app(settings_file()))
