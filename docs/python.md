# Using it from Python

Everything the `spotyt` command does with playlists is also available as a Python library. The command and its menu are built on it.

Install it first and set up the Spotify login, see [Setup](setup.md).

```python
from spotyt import Pipeline
from spotyt.errors import SpotytError

pipeline = Pipeline(output_dir=".", threads=3)
try:
    playlist, counts = pipeline.run("My Playlist")
    print(counts["success"], "new songs in", playlist.songs_folder)
except SpotytError as error:
    print(error)
```

`run()` exports the playlist, searches the videos and downloads the songs. If there is an earlier run, it continues that one.

The library never prints anything and never asks in the terminal. You get results, exceptions, log messages and calls to your own functions.
The one thing it opens is the browser, if a step needs a login and there is no saved one that works.

## Step by step

```python
from spotyt import Pipeline

pipeline = Pipeline()
playlist = pipeline.export("My Playlist")         # Spotify's list, saved as JSON
playlist = pipeline.search(playlist)              # finds a video for each song
counts = pipeline.download(playlist)              # MP3s with tags and covers
result = pipeline.push(playlist, privacy="unlisted")   # optional: a playlist on YouTube
print(result["url"])
```

Later, `load()` gets the playlist from the files again:

```python
playlist = pipeline.load("My Playlist")
pipeline.search_missing(playlist)                 # only songs without a video
pipeline.download(playlist)
```

Where a method takes the name of a playlist, you can use its name or a part of it, its URL, its ID, or its number in `playlists()`.
Ask the same way each time, because the files are named after it. More about that is in [Usage](usage.md).

## Pipeline

```python
Pipeline(output_dir=".", threads=3, covers=None, search=None, download=None, login_folder=None,
         on_other_options=None, export=None, tags=None, lyrics=None, sound=None, files=None, preset=None)
```

| Parameter | What it is |
|---|---|
| `output_dir` | The folder that gets `out/` and `songs/`. Default: the current one |
| `threads` | Songs handled at the same time, 0 to 8. 0 means one by one |
| `export`, `search`, `download`, `tags`, `covers`, `lyrics`, `sound`, `files` | Settings, see [below](#settings) |
| `preset` | The name of a ready-made or own preset, such as `"jellyfin"` |
| `login_folder` | Where the logins are saved. Default: `~/.spotyt` |
| `on_other_options` | Your function that decides if a playlist was made with other options, see [below](#when-the-options-differ) |

Creating a `Pipeline` doesn't log in. That happens when a step first needs it. Use keywords for the parameters, as in all examples here.

### Getting songs

```python
run(playlist, fresh=False)
run_liked_songs(limit=None, fresh=False)
sync(playlist)
sync_liked_songs()
new_songs(playlist)
```

- `run()` and `run_liked_songs()` return `(playlist, counts)`, with the counts of `download()`. `fresh=True` exports and searches again.
  Songs that are already downloaded are kept. With a `limit`, the liked songs are always exported and searched again
- `sync()` and `sync_liked_songs()` also add the songs that are new on Spotify since the earlier run. They return the same as `run()`
- `new_songs()` returns the list of songs that `sync()` would add, and changes nothing. It takes a `Playlist`, not a name

### The steps

```python
playlists()
name_of(playlist)
export(playlist)
export_liked_songs(limit=None)
search(playlist)
search_missing(playlist)
download(playlist, on_progress=None)
push(playlist, privacy="private", title=None)
```

| Method | Takes | Returns |
|---|---|---|
| `playlists` | | A list of dictionaries with `name`, `id`, `tracks` (how many), `public`, `url`, `owner`, `snapshot_id` |
| `name_of` | a name | The name that its files have |
| `export` | a name | A `Playlist` |
| `export_liked_songs` | | A `Playlist` with the newest songs first |
| `search` | a `Playlist` | The same `Playlist`, now with videos. Starts with a new download state |
| `search_missing` | a `Playlist` | A list of the songs that have a video now |
| `download` | a `Playlist` | The counts, see [Progress and counts](#progress-and-counts) |
| `push` | a `Playlist` | `{"url", "added", "failed", "left", "unmatched"}` |

`push()` creates a new playlist each time. `privacy` is `"private"`, `"unlisted"` or `"public"`, and `title` is its name if it should be another one.
In the result, `left` is how many videos didn't fit in today's quota, and `unmatched` how many songs have no video.

### Earlier runs

```python
load(playlist)
load_export(playlist)
earlier_run(playlist)
earlier_liked_songs()
earlier_files(searched=True)
open_file(path, songs_folder=None)
```

- `load()` returns the `Playlist` with its videos, or as it was exported if there was no search yet. `load_export()` always returns it without videos
- `earlier_run()` and `earlier_liked_songs()` return the `Playlist` that `run()` and `run_liked_songs()` would continue, or `None`
- `earlier_files()` returns the paths of the JSON files in `out/`, newest first. With `searched=False`, those of the export
- `open_file()` returns a `Playlist` from any JSON file of the export or the search. `songs_folder` is where its MP3s are or should go

### Songs you already have

All of these take a `Playlist`. What they do is explained in [Your library](library.md) and [Tags and sound](tags-and-sound.md).

```python
check(playlist, on_progress=None)
update(playlist, preview=False, on_progress=None)
undo_update(playlist, on_progress=None)
update_covers(playlist, on_progress=None)
add_lyrics(playlist, again=False, on_progress=None)
adjust_sound(playlist, preview=False, on_progress=None)
rename(playlist, preview=False, on_progress=None)
add_details(playlist)
without_details(playlist)
```

- `preview=True` changes nothing and returns what would happen
- `again=True` also asks for songs that had no lyrics last time
- `add_details()` returns how many songs still lack something. `without_details()` returns how many it could add something to
- `check()` returns lists of songs, the others return counts, see [Progress and counts](#progress-and-counts)

```python
from spotyt import Pipeline, Tags

pipeline = Pipeline(tags=Tags(clean_titles=False, artists="first"))
playlist = pipeline.load("My Playlist")

def show(done, total, song, result, changes):
    for tag, (before, after) in changes.items():
        print(song["spotify"]["name"], tag, before, "->", after)

pipeline.update(playlist, preview=True, on_progress=show)
pipeline.update(playlist)
pipeline.undo_update(playlist)      # takes it back
```

For the liked songs, use `pipeline.earlier_liked_songs()` instead of `load()`. It returns `None` if there is no earlier run.

## Playlist

The object that goes from step to step. You get it from the methods above.

| Attribute | What it is |
|---|---|
| `name` | The name of its files |
| `songs` | A list with one dictionary per song |
| `export_file` | The JSON file of the export |
| `enriched_file` | The JSON file with the videos and the download state |
| `songs_folder` | Where its MP3s are |
| `unedited_folder` | Where MP3s are kept as they were before their sound was changed |
| `is_searched` | `True` after the search |

The files are `Path` objects. After the export, a song is Spotify's data: `song["name"]`, `song["artists"]` and so on. After the search
that is in `song["spotify"]`, next to `song["youtube"]` (`None` without a video) and `song["download_state"]`.
See [How it works](how-it-works.md) for the format.

If another program changes the enriched file meanwhile, the next step that saves it raises a `FileError`. Then load the playlist again.

## Settings

Each group of options has its own class. Leave out what should stay as usual.

```python
from spotyt import CoverFinder, Download, Files, Lyrics, Pipeline, Search, Sound, Tags

pipeline = Pipeline(
    search=Search(length_difference=10),
    download=Download(quality="192K", speed_limit=None),
    tags=Tags(sort_names=("the", "los", "die")),
    covers=CoverFinder(sizes=(640, 300), sources=("spotify",)),
    lyrics=Lyrics(lyrics="timed"),
    sound=Sound(volume="file"),
    files=Files(names="{artist}/{title}"))
```

| Parameter | Class | For |
|---|---|---|
| `export` | `Export` | Reading Spotify's lists |
| `search` | `Search` | Choosing the video |
| `download` | `Download` | Quality, waits, blocks, duplicates |
| `tags` | `Tags` | What is written into the MP3s |
| `covers` | `CoverFinder` | Sizes and sources of covers, and how they are converted |
| `lyrics` | `Lyrics` | Which lyrics, and where they go |
| `sound` | `Sound` | Volume, silence, SponsorBlock |
| `files` | `Files` | Names and folders of the MP3s |

[Options](options.md) explains all of them. The command and Python use the same values, only written differently:

| Command | Python |
|---|---|
| `none` | `None` |
| on and off, such as `--no-clean-titles` | `True` and `False` |
| `5-15` | `(5, 15)` |
| `640,300` | `(640, 300)` |

Most names are the same with `_` instead of `-`. Some are shorter, because the class already says what they are for: `--cover-sizes` is
`CoverFinder(sizes=...)`, `--lyrics-place` is `Lyrics(place=...)` and `--file-names` is `Files(names=...)`. Your editor or
`help(spotyt.Download)` shows the names and defaults. A value that isn't possible raises a `ValueError` right away.

### Presets

```python
from spotyt import Lyrics, Pipeline

Pipeline(preset="jellyfin")
Pipeline(preset="jellyfin", lyrics=Lyrics(lyrics="off"))
```

A settings object replaces everything the preset has for that group. The second one uses the preset's file names, but nothing of its lyrics options.
A preset that doesn't exist raises a `ValueError`.

## Progress and counts

Give a method an `on_progress` function, and it is called each time a song is finished:

```python
def show(done, total, song, result):
    print(f"{done}/{total} {song['spotify']['name']}: {result}")

counts = pipeline.download(playlist, on_progress=show)
```

`result` is one of the words that are also the keys of the counts:

| Result of `download()` | Meaning |
|---|---|
| `success` | Downloaded, with tags and cover. Also if the MP3 was there and only those were missing |
| `skipped` | Already there, or the same song as another one in the playlist |
| `unavailable` | No video was found, or it failed too often |
| `failed` | The download failed. The next run tries it again |
| `metadata_failed` | Downloaded, but tags or cover are missing |

The other methods have their own words, and some give your function one more value:

| Method | Results | Fifth value |
|---|---|---|
| `check` | `fine`, `broken`, `wrong_length`, `missing` | An explanation, or `""` |
| `update`, `undo_update` | `changed`, `same`, `failed`, `missing` | `{tag: (values before, values after)}` |
| `update_covers` | `updated`, `kept`, `failed`, `missing` | |
| `add_lyrics` | `timed`, `plain`, `kept`, `none`, `failed`, `removed`, `missing` | |
| `adjust_sound` | `changed`, `same`, `kept`, `no_unedited`, `failed`, `missing` | A `Change` with `edit` (of the sound) and `gain` (volume tags), or `None` |
| `rename` | `changed`, `same`, `failed`, `missing` | `(name, new name)` |

- `missing` means that the song isn't downloaded
- `check()` returns a list of songs for each word, not a number
- `rename()` only calls your function for MP3s that get another name
- In `adjust_sound()`, `kept` songs have volume tags from another program. `no_unedited` songs were changed before, and their unedited file is gone
- With several threads, songs finish in any order. `done` still counts up, and your function is always called in the thread that called the method
- An exception in your function stops the run. What was downloaded until then is saved

## When the options differ

The options that a playlist's songs were made with are remembered. If you use others later, `on_other_options` decides what happens:

```python
def decide(playlist, changes):
    for change in changes:
        print(change.option.name, change.before, "->", change.now)
    return "same"

pipeline = Pipeline(on_other_options=decide)
```

| Answer | What happens |
|---|---|
| `"new"` | Goes on with the new options |
| `"same"` | Goes on with the options from before, only for this playlist and this call |
| `"stop"` | Raises a `SpotytError` before any song is changed. Every other answer does the same |

`before` and `now` are texts, written as in the command.

- When songs are downloaded or searched, `"new"` only affects those songs. The ones you have stay as they are.
  Without a function, the answer is `"new"`, with a warning in the log
- `update()`, `adjust_sound()` and `rename()` also call it, with `preview=True` as well. There, `"new"` changes the songs you have.
  Without a function they do that without a warning
- `update_covers()` and `add_lyrics()` don't call it. They always use the new options

## Errors

All errors of the steps are a `SpotytError`, and their text is ready to show to a user. They are in `spotyt.errors`:

| Error | When |
|---|---|
| `SpotytError` | All of the below, and other problems, such as a playlist that wasn't searched yet |
| `LoginError` | Spotify or YouTube needs a login, or settings in `.env` are missing |
| `SpotifyError` | A request to Spotify failed, or the playlist wasn't found. `status` has the HTTP status, or `None` |
| `FileError` | A file can't be read or written, or another run is using it |
| `DamagedFile` | A `FileError`: some songs in a JSON file can't be used. The file stays as it is |
| `ToolMissing` | yt-dlp, ffmpeg or Node.js isn't installed |
| `YouTubeError` | YouTube or YouTube Music refused a request or can't be reached |
| `YouTubeBlocked` | A `YouTubeError`: YouTube still refuses downloads after all pauses |
| `QuotaExceeded` | A `YouTubeError`: YouTube accepts nothing more today |

What each method can raise. `FileError` is possible in all that use files, so it is only listed where it has a special reason:

| Method | Raises |
|---|---|
| `playlists` | `LoginError`, `SpotifyError` |
| `name_of`, `earlier_run` | `LoginError` and `SpotifyError`, if they have to ask Spotify |
| `load`, `load_export` | The same, and `FileError` if the playlist wasn't exported yet |
| `load`, `earlier_run`, `earlier_liked_songs`, `open_file` | `DamagedFile` |
| `export`, `export_liked_songs` | `LoginError`, `SpotifyError`, `SpotytError` if it isn't clear which files to use |
| `search` | `SpotytError` without songs, `YouTubeError` if every search fails |
| `search_missing` | `YouTubeError` if YouTube Music can't be reached |
| `download` | `ToolMissing`, `YouTubeBlocked` |
| `push` | `LoginError`, `YouTubeError`, `QuotaExceeded` if not even the playlist can be created, `SpotytError` without any video |
| `new_songs` | `LoginError`, `SpotifyError`, `SpotytError` if it isn't known which list on Spotify it is |
| `run`, `run_liked_songs`, `sync`, `sync_liked_songs` | Everything that their steps raise |
| `check`, `adjust_sound` | `ToolMissing` without ffmpeg |
| `undo_update` | `SpotytError` if there is nothing to take back |
| `add_details` | `LoginError` |

- `search_missing`, `download`, `push`, `new_songs` and the methods for songs you already have need a playlist that was searched.
  Without that they raise a `SpotytError`. The exceptions are `check()` and `update_covers()`, which report all songs as `missing`, and `without_details()`
- One failed song is not an error. It is in the counts, and the others continue
- If the quota runs out while `push()` adds videos, that is no error either. The rest is in `left`
- Wrong settings, presets or numbers of threads raise a `ValueError`, which is not a `SpotytError`
- If a download is stopped, by an error or with Ctrl+C, everything finished is saved. The next `run()` or `download()` continues

## Log messages

Without any setup, you see nothing. To get the messages that the command shows:

```python
from spotyt.log import setup_logging

setup_logging("my_script")                    # all messages
setup_logging("my_script", quiet=True)        # only warnings and errors in the terminal
setup_logging("my_script", level="DEBUG")     # more details
```

This writes to the terminal and to `logs/my_script.log` in the current folder. It returns a logger for your own messages.
`reset_logging()` from the same module turns it off again.

If your program already uses Python's `logging`, leave this out. All messages come from the logger `spotyt` and the ones below it,
so they go where your other messages go:

```python
import logging

logging.basicConfig(level=logging.INFO)
logging.getLogger("spotyt").setLevel(logging.WARNING)   # only problems
```
