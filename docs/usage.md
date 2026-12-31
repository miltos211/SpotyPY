# Usage

How to get songs from Spotify as MP3s, keep a playlist up to date, and create it on YouTube.
Install and log in first, see [Setup](setup.md).

## The most common commands

```bash
spotyt                               # a menu that asks what to do
spotyt list                          # your playlists, with their numbers
spotyt run "My Playlist"             # export, search and download, or continue an earlier run
spotyt sync "My Playlist"            # get the songs added on Spotify since then
spotyt run --liked-songs             # your liked songs
spotyt push "My Playlist"            # create the playlist on YouTube
```

`spotyt --help` lists all commands, `spotyt COMMAND --help` shows everything a command accepts.
Commands for songs you already have (`check`, `update`, `covers` and others) are in [Your library](library.md).

## The menu

`spotyt` without a command opens the menu:

1. Run everything (export, search, download)
2. Continue an earlier run
3. Show my playlists
4. One step only
5. Create a YouTube playlist
6. Get songs that are new on Spotify

Where it asks for a playlist, type its name, number, URL or ID, or `L` for your liked songs.
Where it asks for an earlier run, choose from the list (newest first), or `F` to open any other JSON file from an export or a search.
If that file is outside `out/`, you can also say where its songs are.

The menu accepts options too, but then the word `menu` is needed: `spotyt menu -o ~/Music`.

## Run: everything at once

```bash
spotyt run "My Playlist"
```

This does three steps:

1. Export: saves the list of songs from Spotify.
2. Search: finds the video of each song on YouTube Music.
3. Download: saves each song as an MP3 with tags and cover.

One failed song doesn't stop the others. At the end you see how many songs were downloaded, were already there, or failed.

### Continuing a run

Run the same command again. If the search was finished before, `run` skips the export and the search, and only downloads what is missing:

- MP3s that are already there are kept and not downloaded again.
- Songs that failed are tried again. After 3 or more attempts, a song is skipped if at least 80% of them failed.
- Songs whose search failed, for example without a connection, are searched again.
- Songs without a fitting video are not searched again. Use [`search --missing`](#one-step-at-a-time) for those.
- Songs added on Spotify since then are not noticed. Use [`sync`](#sync-get-new-songs) for those.

To download one song again, delete its MP3 and run the command again.

If the songs were made with other options than you use now, you are asked what to do, see [Options](options.md).

### Starting again with --fresh

```bash
spotyt run "My Playlist" --fresh
```

Exports and searches everything again, and forgets earlier failed attempts. MP3s that are already in the playlist's folder are kept,
even if the search now finds another video. For liked songs, read [the note below](#liked-songs) first.

### Stopping with Ctrl+C

You can stop at any time with Ctrl+C. What happens depends on the step:

- During the downloads, the progress is saved and finished songs are kept. The same command continues from there. A song that was only
  half downloaded starts again.
- During the search, nothing is saved yet. The next `run` exports and searches again. Results of an earlier search stay as they were.

### If YouTube blocks the downloads

spotyt waits and tries again by itself, with longer pauses each time. If that doesn't help, it stops, and you can continue some hours later
with the same command. For long runs without supervision:

```bash
spotyt run "My Playlist" --keep-trying
```

Then it doesn't stop, but tries one song about every hour until it works. `--retry-every SECONDS` sets another time (60 or more).
`--keep-trying` also works with `download`, `sync` and `menu`. It isn't remembered, so write it each time.
More about blocks: [Troubleshooting](troubleshooting.md).

## Sync: get new songs

```bash
spotyt sync "My Playlist" --preview   # only list the new songs
spotyt sync "My Playlist"
spotyt sync --liked-songs
```

`sync` reads the list on Spotify again, and searches only the songs that are new. Then it downloads them, and also anything else
that is still missing from the earlier run. New songs get the same place in the list as on Spotify.

Nothing is removed: songs that you removed on Spotify stay in the list, and their MP3s stay too.

Without an earlier run, `sync` does the same as `run`. `--preview` needs an earlier run.

## Liked songs

```bash
spotyt run --liked-songs --limit 10   # try it with the 10 newest
spotyt run --liked-songs              # all of them
spotyt sync --liked-songs             # later: get the new ones
```

The files are named after the day of the export: `liked_songs_DD-MM-YY`. `run`, `sync` and `status` with `--liked-songs` find the latest
complete run by themselves, from any day.

- `--limit` takes only the newest songs, and works with `run` and `export`. These songs get files of their own
  (`liked_songs_DD-MM-YY_first_10`), and never count as the complete run. A run with `--limit` always exports and searches again.
- `--fresh` on another day makes a new name with a new folder, so all songs are downloaded again. To get new songs, use `sync` instead.

`download`, `push` and a complete `search` don't have `--liked-songs`. Use the name there:

```bash
spotyt status --liked-songs           # shows the name
spotyt push liked_songs_31-12-26 --title "Liked songs"
```

## One step at a time

```bash
spotyt export "My Playlist"
spotyt search "My Playlist"
spotyt download "My Playlist"
```

- `export` saves the list of songs. It also works with `--liked-songs`.
- `search` finds the videos for the last export. If you use it again, it searches all songs again. MP3s that are there are kept.
- `search --missing` searches only the songs without a video. Everything else stays as it is. It also works with `--liked-songs`.
- `download` gets the songs that are missing.

For example, to give songs without a video another chance:

```bash
spotyt search "My Playlist" --missing
spotyt download "My Playlist"
```

## Push: create the playlist on YouTube

```bash
spotyt push "My Playlist"
spotyt push "My Playlist" --privacy unlisted --title "My Mix"
```

This needs a YouTube login, see [Setup](setup.md), and a finished search. The songs don't have to be downloaded.

- `--privacy` (or `-p`) is `private`, `unlisted` or `public`. Default: `private`.
- `--title` is the name on YouTube. Default: the name of the files, such as `My_Playlist`.
- Songs without a video are left out. If a song was downloaded from another video, that one is used.
- YouTube has a daily quota. If it runs out, `push` stops and shows how many videos are missing.
- Each `push` creates a new playlist. It can't continue one that is only half filled.

## Status

```bash
spotyt status "My Playlist"
```

Shows the name of the files, how many songs an earlier run has, and which unusual options it was made with. It changes nothing.

## Choosing a playlist

| What you type | Example | Name of the files |
| --- | --- | --- |
| Name | `"My Playlist"` | `My_Playlist` |
| A part of the name | `"playl"` | `playl` |
| Number from `spotyt list` | `12` | the name of the playlist |
| URL | `https://open.spotify.com/playlist/ID` | `playlist_ID` |
| ID | the 22 letters and digits | the ID |

Names and numbers only work for playlists in your Spotify library. For others, use the URL or ID.

If a name fits several playlists, an exact match is used first. If it still isn't clear, spotyt stops and lists them with their numbers.

The files are named after what you typed, so type the same thing every time. If you use the name once and the URL the next time,
spotyt starts again with new files. `spotyt status` shows which name is used. Numbers can change when your playlists on Spotify change.

Spaces and characters that can't be in file names become `_`. If two playlists would get the same name, the second one gets its Spotify ID
added.

## Where the files are

```
out/My_Playlist.json               # the export
out/My_Playlist-enriched.json      # with videos and the state of each download
songs/My_Playlist/                 # the MP3s
```

For liked songs:

```
out/liked_songs_31-12-26/liked_songs_31-12-26.json
out/liked_songs_31-12-26-enriched.json
songs/liked_songs_31-12-26/
```

`out/` and `songs/` are in the current folder. `-o` puts them somewhere else:

```bash
spotyt run "My Playlist" -o ~/Music/spotyt
```

Use the same folder every time, otherwise earlier runs aren't found. Keep the hidden files in `out/`: `.playlists` remembers which playlist
a name belongs to, and `.options` which options it was made with. The log is always in the current folder, in `logs/spotyt.log`.

An MP3 is called `Title.mp3`. If another song has the same title, it is `Title - Artist.mp3`.
Other names and folders: [Tags and sound](tags-and-sound.md).
If a song is in the playlist from several albums, only one is downloaded: [Your library](library.md).

## Threads

```bash
spotyt run "My Playlist" -t 6     # 6 songs at the same time
spotyt run "My Playlist" -t 0     # one by one
```

`-t` can be 0 to 8, the default is 3. More threads make the search faster. For long downloads they hardly help: all threads share
the waiting time between songs, so that YouTube doesn't block you. See [Options](options.md) to change that.

Two runs can't use the same playlist at once, the second one stops with a message. Different playlists can, but then
YouTube gets twice as many requests, and is more likely to block you.

## In scripts

All commands except the menu run without questions, except for one: if a playlist was made with other options.
Answer it with `--yes` (use the new ones) or `--same-options` (use the earlier ones). Without a terminal to ask in, spotyt stops there.
The first login to Spotify or YouTube also needs you.

- `-q` shows only warnings and errors, `--debug` shows and saves more details.
- The exit code is 0 if it worked. `run`, `sync` and `download` also give 0 if only some songs failed. `push` gives 1 if videos are missing
  because of the quota.

To use it from Python, see [Python](python.md).
