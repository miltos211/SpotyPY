# Songs you already have

How to check songs that are already downloaded, and how to give them other tags, covers, lyrics, sound or names.
The songs are not downloaded again for that.

## A safe order

```bash
spotyt check "My Playlist"               # 1. are the MP3s fine? Changes nothing
spotyt details "My Playlist"             # 2. gets missing album artists, genres and totals from Spotify
spotyt update "My Playlist" --preview    # 3. shows which tags would change. Changes nothing
spotyt update "My Playlist"              # 4. writes them
spotyt update "My Playlist" --undo       # if you don't like it
```

Covers, lyrics, sound and names come after that, see [below](#covers-lyrics-sound-and-names). Rename last, because names can use the same
details as the tags.

All of these commands:

- Need a playlist that was already searched in this folder. Use the same name and the same `-o FOLDER` as when you downloaded it
- Also work with `--liked-songs` instead of a playlist. That is the latest run of all liked songs
- Aren't in the menu
- Leave out MP3s that they don't recognize. A song is found by its file name and the Spotify address or ISRC in its tags. If you renamed or
  moved an MP3 yourself, it counts as "not downloaded"

The commands that change MP3s don't start while another run is using the same songs.
They change a copy of each MP3, which then replaces it. If you stop them, no MP3 is left half written.

## What each command changes

| Command | Changes | Taking it back |
| --- | --- | --- |
| `check` | Nothing | |
| `details` | Only the JSON files in `out/` | Not possible, but it only adds what is missing |
| `update` | Tags, and the cover of songs that get another album | `--undo`, for the last 10 updates |
| `covers` | Covers | Not possible |
| `lyrics` | Lyrics in the MP3 or in a file next to it | `--lyrics off` removes those from `spotyt` |
| `sound` | Volume tags. The sound itself only with `--volume file`, `--trim-silence` or `--sponsorblock` | `--volume off`, if the unedited MP3s were kept |
| `rename` | Names and folders | `rename` with the earlier `--file-names` |

`update`, `sound` and `rename` have `--preview`. `covers` and `lyrics` don't. If you may want your old covers back, copy the songs folder first.

## check

Plays every MP3 without sound and lists two kinds of problems. It needs ffmpeg.

- **broken**: the file can't be read, has errors, or ends too early
- **wrong length**: more than 30 seconds longer or shorter than on Spotify, so it may be another version. `--max-length-difference 10` is
  stricter, `none` doesn't compare lengths

`check` only lists them. To replace a song, delete its MP3 first:

```bash
spotyt run "My Playlist"            # broken: downloads the same video again
spotyt run "My Playlist" --fresh    # wrong length: also searches the videos of the playlist again
```

A new search can find the same video again. Don't use `--fresh` for your liked songs: on another day it downloads all of them again
into a new folder. See [Troubleshooting](troubleshooting.md) for wrong songs.

## details

New exports already have all details. You only need `details` for playlists that were exported by an earlier version or with
`--no-details`, or if Spotify didn't answer. `update` tells you if songs lack something.

It asks Spotify for album artists, release type, genres, how many songs and discs an album has, and the date you added a song.

- It only adds what is missing. What is already in the JSON files stays as it is
- It doesn't change MP3s. `update` writes the details into them
- Spotify only has genres for artists. A song gets those of its first artist who has some
- Songs that Spotify no longer has can stay incomplete. You can run it again at any time

## update

Gives your MP3s the tags that new downloads get. What those are is in [Tags and sound](tags-and-sound.md).

```bash
spotyt update "My Playlist" --preview
spotyt update "My Playlist" --artists first --genres 2    # with other tags than usual
```

The preview shows the first 5 songs in full, then how many songs change for each tag. `--debug` shows every song.

What it changes:

- Tags that `spotyt` writes, if they differ. **If you edited one of them yourself, such as the title, it is written again**
- A tag that you turned off, such as with `--no-version-labels`, is removed, but only if it has the value that `spotyt` wrote
- The cover, only if the song is on several albums in the playlist and its album tag changes. The new one comes from Spotify. If it can't be
  loaded, the song keeps all its old tags and counts as failed

What it never changes:

- The music. It is compared before an MP3 is replaced
- All other tags: your own, those of other programs, lyrics and volume
- File names. If you use `{album}` or other tags in names, run `rename` afterwards

### Options and the question

An option that you don't write has its default, not the value from last time. If the playlist was made with other options, `update` lists the
differences and asks:

- `y` uses the new ones for all songs
- `s` uses the same as before
- `n` or Enter stops

`--yes` and `--same-options` answer that in advance. **If the options are the same as before, `update` starts without a question**, so look
at the preview first. After an update, its options are remembered for the playlist. `sound` and `rename` work the same way.
More in [Options](options.md).

### Taking an update back

```bash
spotyt update "My Playlist" --undo    # the last update. Again: the one before
```

- The last 10 updates of each playlist can be taken back, also one that was stopped halfway
- The old tags, covers and remembered options come back. A tag or cover that was changed again since then stays as it is
- It also works after `rename`
- The MP3s have to be in their place. Songs that aren't there are left out, and that update can't be taken back again later
- The old values are in `out/.undo`. If you delete that folder, nothing can be taken back

`--undo` is only for `update`, not for the other commands.

## Covers, lyrics, sound and names

```bash
spotyt covers "My Playlist"                                      # bigger covers, and in a format that every player shows
spotyt lyrics "My Playlist"                                      # adds lyrics to songs without any
spotyt sound "My Playlist" --preview                             # how loud the songs are. Changes nothing
spotyt sound "My Playlist"                                       # writes that into the tags
spotyt rename "My Playlist" --file-names "{artist}/{title}" --preview
spotyt rename "My Playlist" --file-names "{artist}/{title}"      # a folder for each artist
```

- `covers` replaces a cover if there is a bigger one, or if it doesn't fit the options. Otherwise it stays
- `lyrics` never replaces or removes lyrics from you or other programs. `--again` also asks for songs that had none last time
- `sound` only writes tags by default. Songs with volume tags from another program are left alone. If the sound itself is changed, the MP3s
  without the changes are kept in `unedited/`. With `--no-keep-unedited` there is no way back
- `rename` never replaces a file. Lyrics files and the MP3s in `unedited/` move along, and folders that are empty then are removed. Without
  `--file-names`, all songs go back to one folder and are named after their title

All details and options: [Tags and sound](tags-and-sound.md).

## The same song on several albums

A playlist often has a song from its album and from a best-of, or the original and its remaster. By default you get one MP3 for them, with
the name, year and cover of the original album.

It counts as the same song if all of this fits:

- The title, without additions such as "2011 Remaster" or "Radio Edit"
- The first artist
- The length, with up to 3 seconds of difference
- Both are explicit, or both are clean

Live versions and remixes are different songs.

The original is chosen from the albums in your playlist. `spotyt` doesn't search Spotify for others. It prefers:

1. Albums, then singles, then collections and soundtracks
2. The earliest year
3. The normal edition, not a deluxe edition or a remaster

Spotify's data isn't always right, so sometimes it is the wrong one.

For songs you already have:

- Nothing is deleted, and the original isn't downloaded if you have another version
- If you only have the best-of version, `spotyt update` gives that MP3 the original album. `--preview` shows it, `--undo` takes it back
- If you have both as MP3s, each keeps its own album. If you don't want both, delete one. By default it isn't downloaded again

To change this:

```bash
spotyt run "My Playlist" --duplicates keep              # download all versions
spotyt update "My Playlist" --no-original-album         # each song keeps the album it has in the playlist
```

Entries with the same ISRC are exactly the same recording. They always share one MP3, also with `--duplicates keep`.

## Tools

The scripts in `tools/` are for special cases. Run them in the project folder, with its Python environment.

### Compare the JSON with the MP3s

`spotyt run` and `spotyt download` look at the MP3s themselves, so you don't need this to continue a run or after deleting songs.
It is useful for a list of what is missing, or in scripts.

```bash
python tools/json_sync.py                                                                    # asks for the files
python tools/json_sync_batch.py out/My_Playlist-enriched.json songs/My_Playlist --dry-run    # preview
python tools/json_sync_batch.py out/My_Playlist-enriched.json songs/My_Playlist              # changes the JSON
```

- It only changes the download state of songs in the JSON file, never an MP3. Before that it saves a copy next to it, called
  `My_Playlist-enriched.json.backup.` and a number
- It lists songs that are missing or can't be read. It doesn't play them, so `spotyt check` finds more
- Songs that were left out because you have them from another album also count as missing here
- The second script ends with 0 if everything is there, 1 if songs are missing or a path is wrong, and 2 after an error

### List the YouTube links

```bash
python tools/json_cleaner.py
```

Asks for an enriched JSON file and writes the YouTube links of its songs into a text file, one per line, for other programs.
If that text file exists already, it is replaced without a question.
