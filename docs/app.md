# Running an App

`app` runs an application.
Give it the root component, already called with its arguments,
and run it on an event loop with `asyncio.run`:

```python
import asyncio

from counterweight import app
from counterweight.components import component
from counterweight.elements import Text


@component
def root(name: str) -> Text:
    return Text(content=f"Hello, {name}!")


if __name__ == "__main__":
    asyncio.run(app(root("world")))
```

It switches the terminal to its alternate screen, reads input raw and turns on mouse reporting,
then renders the root and handles input until something returns [`Quit`][counterweight.controls.Quit],
which by default Ctrl+C does.
It restores the terminal before it returns,
and before an error raised in a component, a handler or an effect propagates out of it.

## Stopping it

An app stops when something returns `Quit`, which makes `app` return,
or when the task running it is cancelled.
Cancelling it stops it as quitting does:
its effects are cancelled, what they print as they stop is printed,
a program it's suspended to run is hung up,
an inline app leaves its last frame in the terminal, and a recording ends with an exit of 0.
Then `app` raises the [`CancelledError`][asyncio.CancelledError], as asyncio expects,
so an `asyncio.timeout` or a task group around it can tell it was cancelled.

Ctrl+C is a key press, not an interrupt, since the app reads its terminal raw,
and by default it returns `Quit`.
An interrupt sent from outside, with `kill -INT`, quits the app too,
unless `app` is given `quit_on_interrupt=False`,
in which case the interrupt goes to whatever handler the process has:
under `asyncio.run`, that cancels the task `asyncio.run` runs.

An app whose terminal hangs up, as when its window or the connection to it closes,
stops as quitting does, and `app` returns,
as soon as it reads the end of its input or fails to write to the terminal.
A program run in a terminal is usually ended by the `SIGHUP` a hangup sends first,
but an app whose terminal isn't its process's, such as one of several sharing a process, gets no `SIGHUP`.
The terminal has gone, so the app hands nothing back to it,
and nothing the app wrote is left in `output_stream`'s buffer to raise `OSError` when the stream is closed.
An `output_stream` of a type of your own, rather than a file `open` returns or `sys.stdout`,
does its own buffering, so closing it can still raise the `OSError`.

## Sharing a process with other apps

`app`'s defaults suit an app that has its process's terminal to itself,
since signal handlers, `sys.stdout` and `sys.stderr`, and the process group belong to the whole process.
A process that runs several apps at once, each on a terminal of its own,
such as a server that gives each connection an app, passes each app:

- **`quit_on_interrupt=False`**,
  so an interrupt (`SIGINT`) reaches the server's handler rather than quitting whichever app started last.
- **`resizes`**, an async iterable of [`TerminalResized`][counterweight.events.TerminalResized] events,
  in place of the `SIGWINCH` the process's own terminal sends.
  Each carries the terminal's new size, at least one column by one row,
  or no size, for the app to read it again from the terminal `output_stream` writes to,
  as an event for a terminal that reports zero columns or rows should.
- **`capture_output=False`**, so one app's stray `print` doesn't land on another's terminal.
- **`stdout` and `stderr`**, each the stream it passes as `output_stream`,
  so what the app prints with [`Print`][counterweight.controls.Print] goes to the app's own terminal,
  not to the server's standard output or standard error.
- **`unclaimed_keys` without [`Suspend.to_shell`][counterweight.controls.Suspend.to_shell] for Ctrl+Z**,
  which stops the whole process group, as a shell's job control does, so one connection's Ctrl+Z would stop the server.

Then `app` installs no signal handlers of its own,
though a [`Suspend.to_program`][counterweight.controls.Suspend.to_program] swallows `SIGINT` and `SIGQUIT`
for the whole process while its program runs.
An app stops on its own when its connection's terminal hangs up,
and the server stops one any other time by cancelling the task that runs it.

## Where it draws

`app`'s `viewport` says where on the terminal the app draws.
[`FullScreen()`][counterweight.FullScreen], the default, fills the alternate screen,
as `vim` or `htop` do, and leaves the main screen as it found it.
[`Inline()`][counterweight.Inline] draws in a region below the prompt, as tall as the root's content,
which leaves its last frame in the terminal when the app stops (see [Inline Apps](inline.md)).

## What else it takes

The rest of `app`'s parameters each belong to a part of the framework, with its own page:

| To | Pass | See |
| --- | --- | --- |
| Title the terminal window | `title` | [`SetTitle`][counterweight.controls.SetTitle] |
| Change what Ctrl+C and Ctrl+Z do, or give other keys defaults | `unclaimed_keys` | [Keys the terminal would act on](input-handling/events.md#keys-the-terminal-would-act-on) |
| Read the time in another time zone, or freeze it | `clock` | [`use_clock`](hooks/use_clock.md) |
| Drive it without a person, or without a terminal | `autopilot`, `headless`, `dimensions` | [Autopilot](autopilot.md#driving-an-app) |
| Record it as an asciicast | `recording` | [Recording](autopilot.md#recording) |
| Catch components that go stale | `check_purity` | [Performance](performance.md#how-do-i-catch-stale-output) |
| Let garbage collection run in the middle of a frame | `collect_garbage_between_frames` | [Performance](performance.md#when-not-to-pause-it) |
| See other libraries' debug logs in the devlog | `log_levels` | [The devlog](performance.md#the-devlog) |
| Match a font that isn't twice as tall as it is wide | `cell_aspect_ratio` | [Gradients](styles/gradients.md#what-cells-change) |
| Draw on a terminal other than standard input and output | `input_stream`, `output_stream` | [Running programs](terminals/programs.md) |
| Share a process with other apps | `resizes`, `quit_on_interrupt`, `capture_output`, `stdout`, `stderr`, `unclaimed_keys` | [Sharing a process](#sharing-a-process-with-other-apps) |
| Print to streams other than standard output and standard error | `stdout`, `stderr` | [Printing](inline.md#printing) |
| Leave `sys.stdout` and `sys.stderr` alone | `capture_output` | [Stray prints](inline.md#stray-prints) |

## Which version is running

`counterweight.__version__` is the version installed,
which `counterweight version` prints too.

## API

::: counterweight.app
::: counterweight.FullScreen
::: counterweight.Inline
::: counterweight.__version__
