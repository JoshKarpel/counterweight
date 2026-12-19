# `use_file`

`use_file_text` and `use_file_bytes` give a component a file's contents and keep them current,
re-running the component whenever the file changes, wherever the change was made.
Use them for settings the user edits in another program,
or a credential mounted as a file, which then rotates without restarting the app.

Here the settings come from a TOML file, and `e` opens it in the user's editor.
Nothing reads the file again when the editor exits: each save already showed up as it was made.

<!-- example: use_file_settings.py:example -->

![The settings file's theme, font size, and autosave](../assets/use-file-settings.svg)

## Reading

The hook reads the file as the component mounts, so the first render has its contents.
While there's no file at the path, it returns `None`, until a file is made there.
It reads again in the render that passes a new path, or, for `use_file_text`, a new `encoding`, `errors`, or `newline`.

A file that exists but can't be read, such as a directory or one the app isn't allowed to read,
raises from the render that mounts the component, or from the app once it has mounted, as an error in an effect does.
So does text that doesn't decode, unless `errors` says how to handle it.

Each read takes the whole file, on the event loop, so these hooks suit files small enough to read between frames,
such as settings and secrets, rather than a growing log.

## Watching

The hook watches the file's directory with [watchfiles](https://watchfiles.helpmanual.io/),
rather than the file itself, which would only see an edit made in place.
That way it sees each of the ways a file changes:

- An edit in place.
- An editor's save, which writes a new file and renames it over the old one.
- An update to a Kubernetes secret or config map mounted as a volume,
  which swaps a symlink the file is read through to a new directory.
- A file made where there was none, even in a directory made after the component mounted.
- An edit to the file a symlink links to, in whatever directory it's in.

It also reads the file again each second nothing changes,
which catches a change the filesystem doesn't report, such as one on a network filesystem,
or one in a directory the app can enter but not list, which it can't watch.
The component re-runs only when the contents differ from what it last had.

Each mounted hook holds its own watch.
On Linux, that's an inotify instance, and the kernel limits how many each user can have (128 by default),
counting every program they run, so read a handful of files this way, not one per row of a long list.

## API

::: counterweight.hooks.use_file_text
::: counterweight.hooks.use_file_bytes
