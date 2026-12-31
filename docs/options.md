# Options

How to change what `spotyt` does, what it remembers for each playlist, and how to use several options at once with a preset.
The full list is in the [table](#all-options) at the end.

You don't need any options to start. The defaults put all songs in one folder, in the best quality, without changing their sound.

## Using options

Write them behind the command:

```bash
spotyt run "My Playlist" --quality 192K --no-lyrics-fallback
```

```bash
spotyt options                    # explains every option, with its default and its name in Python
spotyt options "My Playlist"      # also shows what this playlist was made with
spotyt options --liked-songs      # the same for your liked songs
spotyt run --help                 # the options of one command
```

Each command only takes the options that matter for it. `run`, `sync` and the menu (`spotyt menu`) take all of them.

How to write the values:

- On and off: `--clean-titles` or `--no-clean-titles`
- Lists with commas: `--cover-sizes 640,300`
- Ranges with a dash: `--sleep 5-15`
- `none` turns a limit off, if the table says so: `--speed-limit none`
- Values with spaces or brackets in quotes: `--file-names "{artist}/{title}"`

Times are in seconds, `--loudness` is in LUFS, `--max-peak` and `--silence-level` are in dB.

## Which value is used

1. What you type
2. The preset you give with `--preset`
3. The default

What a playlist was made with is remembered, but never used silently. If it differs from the values above, most commands ask you first.

## What is remembered

Options with a `*` in the table change how the songs turn out. `spotyt` remembers them for each playlist, together with the name of the
preset. They are in `out/.options`, in the folder you use with `-o`. The other options, such as waits and timeouts, only count for the
command you type them in.

```bash
spotyt status "My Playlist"       # its preset, and what is different from the preset and the defaults
```

## If the options are different

New songs made with other options won't match the ones you have. So if a playlist already has songs, `spotyt` asks before it continues:

```
My Playlist has songs that were made with other options:
  quality: 192K before, 0 now
  clean-titles: off before, on now
New songs won't match the ones you have. To change those as well, use: spotyt update Are you sure?
y = yes, use the new ones, s = the same as before, n = stop (y/s/N):
```

| Answer | What happens |
| --- | --- |
| `y` | New songs get the new options, and these are remembered. Songs you have stay as they are |
| `s` | This command uses the options from before. What is remembered stays, so without them you are asked again next time |
| `n` or Enter | Stops |

To answer in advance, for example in scripts:

```bash
spotyt run "My Playlist" --yes             # or -y: the new ones
spotyt run "My Playlist" --same-options    # the ones from before
```

- `--same-options` can't be used together with `--preset` or an option with a `*`
- If nobody can answer, such as in a scheduled job, the command stops and names these two flags
- You can also see this question for a playlist from an older version of `spotyt`, because some of today's defaults didn't exist then

Not every command asks the same way:

| Command | What it does |
| --- | --- |
| `run`, `sync`, `download`, `search --missing` | Asks. `y` is only for new songs |
| `update`, `sound`, `rename` | Asks. `y` changes all songs you have. `--preview` shows the differences without asking, and remembers nothing. `sound` also asks about `quality` if it converts MP3s |
| `search`, `covers`, `lyrics` | Doesn't ask, uses the new ones and remembers them |

`covers` and `lyrics` have no `--same-options`, so type the options or the preset of the playlist again.

### Songs you already have

`run`, `sync` and `download` leave them as they are. These commands do, see [Your library](library.md):

| Options for | Command |
| --- | --- |
| Tags | `spotyt update` |
| Covers | `spotyt covers` |
| Lyrics | `spotyt lyrics` |
| Volume, silence and talking | `spotyt sound` |
| Names and folders | `spotyt rename` |

- Another `--quality` only counts for new songs, and for MP3s that `spotyt sound` has to convert. No command changes it for all songs
- Search options only change something when songs are searched. To search all of them again: `spotyt run "My Playlist" --fresh`

## Presets

A preset is several options under one name, for a certain player. There are three ready-made ones:

| Preset | For | What it sets |
| --- | --- | --- |
| `jellyfin` | Jellyfin and similar servers: a folder for each album, and lyrics also in files next to the songs | `--file-names "{albumartist}/{album} ({year})/{track} {title}"`, `--lyrics-place both` |
| `mp3-player` | Small players: the volume is changed in the MP3s, because many can't use volume tags, and covers are smaller | `--volume file`, `--cover-max-width 640` |
| `apple` | Apple Music: plain lyrics, because it would show the times as text | `--lyrics plain` |

Everything else is as usual.

```bash
spotyt presets                                              # all presets, also your own, and what they set
spotyt run "My Playlist" --preset jellyfin
spotyt run "My Playlist" --preset jellyfin --lyrics off     # what you type is used instead of the preset
```

- Give the preset every time. If you leave it out, you get the defaults, and `run` asks because they are different
- `mp3-player` changes the sound of the MP3s. The ones without the change are kept in `unedited/`, see [Tags and sound](tags-and-sound.md)

There is only one copy of your songs. To switch songs you already have to a preset, use the commands for what it sets:

```bash
spotyt rename "My Playlist" --preset jellyfin --preview     # only shows the new names
spotyt rename "My Playlist" --preset jellyfin
spotyt lyrics "My Playlist" --preset jellyfin
```

For `mp3-player` these are `sound` and `covers`, for `apple` it is `lyrics`.

### Your own presets

```bash
spotyt presets --save-preset car --volume file --lyrics off             # only saves it
spotyt run "My Playlist" --save-preset car --volume file --lyrics off   # saves it and uses it
spotyt run "My Playlist" --preset car
spotyt presets --save-preset server --preset jellyfin --lyrics off      # starts with what another preset has
spotyt presets --delete car
```

- A name can have letters, numbers, spaces, `-` and `_`. The names of the ready-made ones are taken
- Every option can be in a preset, also those without a `*`
- To change a preset, delete it and save it again. Saving never replaces another one
- Deleting a preset changes no songs. Ready-made ones can't be deleted
- They are saved in `~/.spotyt/presets.json`, so they work for every output folder

## All options

Options with a `*` are remembered for each playlist. Shorter waits and higher speeds make it more likely that YouTube blocks you, see
[Troubleshooting](troubleshooting.md). For the same options in Python, see [Python](python.md).

<!-- options: made by python -m tests.support.readme -->
| Option | Default | What it does |
| --- | --- | --- |
| `--export-tries` | 2 | How often Spotify's list is read if it says there are more songs than it sent. 1 only warns |
| `--details` | on | Also save genres and how many songs each disc has. Takes about one more request for every 10 songs |
| `--details-pause` | 0.2 | Wait between two of these requests |
| `--length-difference`* | 5 | How much longer or shorter a video with another title or artist name can be than the song |
| `--max-length-difference`* | 30 | Never use a video that is longer or shorter than the song by more than this, even if its name fits. none allows any length |
| `--explicit`* | same | If there is a clean and an explicit version. same takes the one Spotify has, prefer the explicit one if there is one, any doesn't care |
| `--candidates`* | 5 | How many of the songs found are compared. Later ones, and normal videos, have to fit in every way |
| `--warn-after-empty` | 10 | Warn if this many searches in a row find no official song at all. Then YouTube Music probably changed something. 0 never warns |
| `--search-pause` | 0.1 | Wait between two searches, also with several threads |
| `--quality`* | 0 | Of the MP3s, from 0 (best) to 10 (smallest files), or a bitrate such as 192K |
| `--lyrics-fallback`* | on | If the video doesn't work, look for a lyrics video of the song |
| `--lyrics-timeout` | 30 | For each search for a lyrics video. There are up to four per song |
| `--duplicates`* | skip | If the playlist has a song from several albums, such as the original and a best-of: skip downloads only one, the original if it can, keep downloads all. Exactly the same recording is always downloaded once. Never deletes any |
| `--speed-limit` | 1 | MB per second for each song, or none |
| `--sleep` | 5-15 | Random wait before each download |
| `--timeout` | 300 | For one download, with its wait |
| `--pace` | 10-20 | Random time between the starts of two songs, for all threads together, or none |
| `--free-songs` | 50 | How many songs start faster than that. Ends early if YouTube blocks us |
| `--pauses` | 120,300,900 | How long everything waits when YouTube blocks us, longer each time. After the last one the run stops |
| `--retry-every` | none | Instead of stopping then, try one song this often until it works, or none. --keep-trying is the same as 3600 |
| `--artists`* | all | Who is written as the artist: all including guests, or only the first |
| `--artist-separator`* | ;  | Between several artists. Commas are part of some names, such as Tyler, The Creator |
| `--separate-artists`* | on | Also write each artist on their own (ARTISTS), so that programs such as Jellyfin can find the song under each of them |
| `--album-artist`* | album | album writes the artist of the album, so its songs stay together. song writes everyone on the song |
| `--clean-titles`* | on | Move "2011 Remaster", "Radio Edit" and the like from the title to the subtitle. Remixes, live and acoustic versions keep their title |
| `--version-labels`* | on | Also write Remix, Live, Acoustic, Instrumental or Demo on its own (VERSION), if the title says so |
| `--sort-names`* | the,a,an | Sort artists without these words at the start, so The Killers are under K. none turns it off |
| `--earliest-year`* | on | If the playlist has the same recording from several albums, use the earliest year for all of them |
| `--original-album`* | on | If the playlist has a song from several albums, but only one MP3 of it: write the original album with its year and cover, not a best-of |
| `--totals`* | on | Write how many songs and discs there are as well, such as 7/10 |
| `--compilation`* | on | Mark albums by various artists as compilations |
| `--genres`* | 1 | How many genres are written. 0 writes none |
| `--release-type`* | on | Write if it is from an album, a single or a compilation |
| `--date-added`* | off | Write the date you added the song on Spotify (SPOTYT_ADDED) |
| `--cover-sizes`* | original,640,300 | Widths in pixels, tried in this order. Spotify has original, 640, 300 and 64 |
| `--cover-sources`* | spotify,youtube | Tried in this order. spotify has the album cover, youtube the picture of the video |
| `--youtube-cover-sizes`* | 640,300 | Like cover-sizes, for pictures from YouTube. Usually the same without the original |
| `--cover-jpg`* | on | Turn covers that simple players can't show into normal JPGs: other formats, colors for printing (CMYK), grayscale and progressive ones |
| `--cover-max-width`* | none | Make wider covers smaller, or none |
| `--cover-max-kb`* | none | Compress covers that are bigger than this, or none. Some players don't show big ones |
| `--cover-quality`* | 2 | Of covers that are converted, from 1 (best) to 31. Too big ones get less if they need to |
| `--cover-retries` | 3 | How often a cover is tried if the connection fails |
| `--cover-timeout` | 15 | Wait for an answer about a cover |
| `--lyrics`* | best | From lrclib.net. best takes timed ones, which players can show line by line, or plain ones if there are none. timed and plain take only those. off adds none |
| `--lyrics-place`* | mp3 | Write them into the mp3, into a file next to it (.lrc if they are timed, otherwise .txt), or both |
| `--lyrics-length-difference`* | 5 | If the MP3 is longer or shorter than the song by more than this, the times would be wrong, so it gets no timed lyrics. none doesn't care |
| `--lyrics-pause` | 2 | Wait between two questions to lrclib.net. It refuses who asks too fast. Then the pauses get longer |
| `--lyrics-tries` | 3 | How often it is asked for a song if it doesn't answer |
| `--lyrics-answer-timeout` | 20 | Wait for an answer from lrclib.net |
| `--volume`* | tags | So that all songs are equally loud. tags only writes how loud a song is, for players that can use it (ReplayGain, Sound Check). file changes the volume in the MP3, which works everywhere. The quiet and loud parts of a song keep their difference. off does nothing |
| `--loudness`* | -14 | How loud songs should be. Lower is quieter. Spotify uses -14 as well |
| `--max-peak`* | -1 | Songs are made louder only until their loudest moment reaches this, so that nothing is distorted |
| `--trim-silence`* | off | Remove long silence at the end of songs. Changes the MP3 |
| `--silence-over`* | 3 | How long it has to be for that |
| `--silence-kept`* | 1 | How much of it stays |
| `--silence-level`* | -60 | What is quieter than this counts as silence |
| `--sponsorblock`* | off | Remove parts without music, such as talking at the start. Only from normal videos and lyrics videos, never from official songs. The users of SponsorBlock (sponsor.ajay.app) mark them, so not every video has them. Changes the MP3 |
| `--keep-unedited` | on | If the sound of a song is changed, also keep the MP3 without the changes, in the folder unedited/. Without it, this can't be taken back |
| `--file-names`* | {title} | What the MP3s are called, in quotes. A / makes folders. Possible: {title}, {artist} (the first one), {artists}, {albumartist}, {album}, {year}, {track} and {genre}. For one folder per album: {albumartist}/{album} ({year})/{track} {title} |
<!-- end of options -->
