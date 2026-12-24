# `use_file`

`use_file`, `use_file_bytes`, and `use_file_text` keep what a component knows of a file current,
re-running the component whenever the file changes, wherever the change was made.
`use_file_bytes` and `use_file_text` return the file's contents,
for settings the user edits in another program,
or a credential mounted as a file, which then rotates without restarting the app.
`use_file` returns the file's status, a `FileStat` that changes exactly when the file does,
for a component that shows when a file was saved,
or that hands the file to something that reads it by its path.

Here the settings come from a TOML file, and `e` opens it in the user's editor.
Nothing reads the file again when the editor exits: each save already showed up as it was made.
It uses `use_file_bytes`, so the component decodes and parses the bytes,
and decides what to show when they don't decode or parse.
`use_file_text` reads the file as text instead, and raises when it doesn't decode (see [Reading](#reading)).

<!-- example: use_file_settings.py:example -->

![The settings file's theme, font size, and autosave](../assets/use-file-settings.svg)

## Following a file without reading it

`use_file` takes the file's status without reading it:
its size, when it last changed, and which file the path names.
Here it shows when a notes file was last saved.

<!-- example: use_file_saved.py:example -->

![The notes file's size and when it was saved](../assets/use-file-saved.svg)

To act on each change, such as reloading a certificate with
[`SSLContext.load_cert_chain`](https://docs.python.org/3/library/ssl.html#ssl.SSLContext.load_cert_chain),
which reads it by its path, put the status in the deps of an effect that does the work.
The effect runs again each time the file changes.
Read the file in an effect rather than while rendering,
because a render that reads the file depends on more than its arguments and its state:
in a `use_memo` keyed on the status,
the file can change between the moment the status was taken and the moment the memo reads,
which [`check_purity`](../performance.md#how-do-i-catch-stale-output) reports as a `StaleMemo`.

## Reading

Each hook reads the file as the component mounts, so the first render has what it read.
While there's no file at the path, it returns `None`, until a file is made there.
It reads again in the render that passes a new path.

`use_file_bytes` and `use_file_text` read the whole file each time it changes, on the event loop,
so they suit files small enough to read between frames, such as settings and secrets.

A file that can't be read, such as a directory passed to `use_file_bytes`,
or a path through a file rather than a directory,
raises from the render that mounts the component, or from the app once it has mounted, as an error in an effect does.

A program that writes a file in place can be caught partway through a write,
so `use_file_bytes` can return half of the old file and half of the new.
Writers that replace the file instead, by writing a new file and renaming it over the old one,
never show a reader a partial file.
Editors save that way, and Kubernetes updates the secrets and config maps it mounts that way.

`use_file_text` reads the file with `Path.read_text`,
which turns `\r\n` and `\r` into `\n` unless `newline` says otherwise.
Bytes that don't decode raise a `UnicodeDecodeError` as a file that can't be read raises, which fails the app,
unless `errors` says how to handle them, such as `"replace"`.
So use it only for files whose writers replace them whole:
a write made in place can be read partway through a character, which doesn't decode.
For a file whose writers you don't control, use `use_file_bytes`, and decide what a failed decode shows.

## Watching

The hooks watch the file's directory with [without-watch](https://www.without.help/without-watch/),
rather than the file itself, which would miss a file made later, and a symlink on the way to it changing.
That way they see each of the ways a file changes:

- An edit in place.
- An editor's save, which writes a new file and renames it over the old one.
- An update to a Kubernetes secret or config map mounted as a volume,
  which swaps a symlink the file is read through to a new directory.
- A file made where there was none, even in a directory made after the component mounted.
- An edit to the file a symlink links to, in whatever directory it's in.

They also read the file again each second nothing changes,
which catches a change the filesystem doesn't report, such as one on a network filesystem,
or one in a directory the app can enter but not list, which it can't watch.
The component re-runs only when what the hook read differs from what it last had.
They notice a file that git ignores like any other.

`use_file` compares statuses, not contents, so it can miss an edit the filesystem gives no new status.
Many systems record the times a file changed in coarse steps (a few milliseconds on Linux),
so an edit in place that keeps the file's size,
made within one of those steps of the moment the hook last took the status, leaves it as it was.
Nothing in the status changes until the next edit.
A file renamed over the old one always gets a new status, since it's a new file.
`use_file_bytes` compares contents, and doesn't miss such an edit.

Each mounted hook holds its own watch, and none holds the file open.
On Linux, a watch is an inotify instance, and the kernel limits how many each user can have (128 by default),
counting every program they run.
Past that, a hook raises an `OSError` from the app.
Follow a handful of files this way, not one per row of a long list.

Starting a watch lists the file's directory, and so does each file made in it later,
on a thread of its own but at a cost in CPU time that grows with the number of files there.
That's a few milliseconds for a hundred files, and tenths of a second for ten thousand,
so keep a file the app follows out of a directory that holds thousands of others and keeps gaining more.
The directories inside it aren't listed, so what they hold costs nothing.

## API

::: counterweight.hooks.use_file
::: counterweight.hooks.use_file_bytes
::: counterweight.hooks.use_file_text
::: counterweight.hooks.FileStat
