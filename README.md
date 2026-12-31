# SpotifyToYT

A comprehensive Python application that transfers Spotify playlists to YouTube Music with high-quality audio downloads, complete metadata tagging, and embedded artwork. Features a robust multi-threaded processing pipeline with extensive debugging capabilities.

## ✨ Key Features

- 🎵 **Complete Spotify Integration** - Export playlists with full metadata
- 🔍 **Smart YouTube Matching** - Advanced search with fallback mechanisms  
- ⬇️ **High-Quality Downloads** - MP3 files with proper metadata and artwork
- 🎨 **Professional Tagging** - Album art, track info, and Spotify URLs
- 🚀 **Multi-threaded Processing** - Concurrent downloads for maximum speed
- 🐛 **Advanced Debugging** - Comprehensive logging system with configurable levels
- 🖥️ **Multiple Interfaces** - Menu, `spotyt` command and Python library
- 📱 **Cross-platform** - Tested on macOS and Linux. Windows should work, but is not tested yet
- 🔒 **Thread-safe Operations** - Robust concurrent processing without race conditions
- 🤖 **Careful with YouTube** - Random waits, and shared pauses when YouTube blocks downloads
- ❤️ **Liked Songs Support** - Export and process your Spotify liked songs library

## 🆕 Recent Updates

**When YouTube blocks downloads** 🤖
- **Slower pace** for long playlists, so that it happens less often
- **All threads pause together**, then one song is tried before the others continue
- **No song is lost** - it is tried again, and a block doesn't count as its failure

**Liked Songs Integration** ❤️
- **Complete library access** - export all your Spotify liked songs
- **Date-based organization** - automatic `liked_songs_DD-MM-YY/` folder structure
- **Test limiting** - `--limit N` for safe testing with large libraries, in files of its own
- **Full pipeline support** - works with all existing processing features

**Enhanced JSON Structure**
- **Download state tracking** - persistent attempt/failure history per song
- **Smart retry logic** - failed tracks intelligently retried with context-aware delays
- **Backward compatibility** - all existing JSON files continue working

**Resume & Recovery System** 🔄
- **Automatic resume** - rerun the download and finished songs are skipped; progress is saved after every song
- **One file per song** - different songs with the same title get the artist added to the filename
- **Smart synchronization** - updates JSON state to match actual downloaded files
- **One-command resume** - `spotyt run` continues where it stopped
- **Safe operation** - automatic backups and dry-run modes for testing

## 🚀 Quick Start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .        # installs the dependencies and the spotyt command
```

Then add your Spotify credentials, see [Setup](#-setup--configuration).

### The menu

```bash
spotyt
```

Asks what to do: run everything, continue an earlier run, do one step only, or create a YouTube playlist.
You choose playlists and earlier runs from a list, or open any other JSON file.

### The `spotyt` command

The same steps without questions:

```bash
spotyt list                          # your playlists, with their numbers
spotyt run "My Playlist"             # export, search and download; continues an earlier run
spotyt sync "My Playlist"            # get the songs added on Spotify since then. Keeps everything that is there
spotyt sync "My Playlist" --preview  # only list them
spotyt run "My Playlist" --fresh     # export and search everything again
spotyt run --liked-songs             # your liked songs
spotyt push "My Playlist"            # create the playlist on YouTube (private)
spotyt push "My Playlist" --privacy unlisted --title "My Mix"
```

Or one step at a time:

```bash
spotyt export "My Playlist"
spotyt search "My Playlist"
spotyt search "My Playlist" --missing   # only songs without a video, after an earlier run
spotyt download "My Playlist"
```

A playlist is chosen by its name (or a part of it), number, URL or ID. The files are named after what you typed,
so use the same one for every step. `spotyt status "My Playlist"` shows that name and whether there is an earlier run.
If two playlists would get the same files, the second one gets its Spotify ID added to the name.
`-o FOLDER` puts `out/` and `songs/` somewhere else.

`sync` also works with `--liked-songs`. It only searches and downloads what is new. Songs that you removed on Spotify stay.
### The same song on several albums

If a playlist has a song from its album and from a best-of, or the original and its remaster, you get one MP3, with the original album, its year
and its cover. It is the same song if title, artist and length fit. Clean and explicit, live and remix versions are different songs.

- The original is an album before a single before a collection or soundtrack, then the earliest one, then the one that isn't a deluxe edition.
  Spotify's data isn't always right about that, so sometimes it is another one
- If you only have the best-of version, that MP3 stays, and `spotyt update` gives it the original album. `--preview` shows it first, `--undo` takes it back
- Nothing you have is ever deleted. If you have the original as well, both keep their own albums
- `--duplicates keep` downloads all of them, `--no-original-album` leaves each song on the album it is on in the playlist

### From Python

```python
from spotyt import Pipeline
from spotyt.errors import SpotytError

pipeline = Pipeline(output_dir=".", threads=3)
try:
    playlist, counts = pipeline.run("My Playlist")      # or export(), search(), download() one by one
    print(counts["success"], "songs in", playlist.songs_folder)
    pipeline.push(playlist, privacy="unlisted")
except SpotytError as error:
    print(error)
```

`counts` has `success`, `skipped` (already there), `unavailable` (no video was found, or it failed too often), `failed`
and `metadata_failed` (downloaded, but tags or artwork are missing). The library never prints or asks anything. `download(playlist, on_progress=...)`
calls your function after each song with `(done, total, song, result)`, where `result` is one of those words,
and `spotyt.log.setup_logging("my_script")` turns on the usual messages.

### Looking after earlier songs

```bash
spotyt check "My Playlist"      # plays every MP3 and lists broken songs and wrong lengths. Changes nothing
spotyt details "My Playlist"    # adds album artists, genres, totals and the date a song was added to the JSON files of earlier versions
spotyt update "My Playlist" --preview    # shows what today's tags would change in the MP3s you have. Changes nothing
spotyt update "My Playlist"     # writes them
spotyt update "My Playlist" --undo       # takes the last update back. Again: the one before, up to 10
```

All of them also work with `--liked-songs`. From Python: `pipeline.check(playlist)`, `pipeline.add_details(playlist)`,
`pipeline.update(playlist, preview=True)` and `pipeline.undo_update(playlist)`.

- Spotify only has genres for artists, so a song gets those of its first artist who has some
- `update` takes all options for tags, such as `--artists first`. An option that you turn off is also taken out of the songs
- It never downloads songs. The music, and tags from you or other programs that `spotyt` doesn't write, stay as they are.
  Covers only change for songs that get the original album. Then the new cover comes from Spotify
  If you changed a tag that `spotyt` does write, such as the title, it is written again
- Use `details` first for songs of earlier versions, otherwise there are no genres, album artists and totals to write
- The old tags and covers are kept in `out/.undo`

### Covers

The biggest cover is tried first: the original (often 1000 to 2000 pixels), 640, then 300 pixels from Spotify, then 640 and 300 from YouTube.
For originals from YouTube as well: `CoverFinder(youtube_sizes=("original", 640, 300))`.
Songs that were downloaded with a small cover can get a bigger one. The music isn't downloaded again:

```bash
spotyt covers "My Playlist"
```

Some players can't show every image. Covers in other formats, in colors for printing (CMYK), grayscale or progressive ones are turned into
normal JPGs, for new songs and with `spotyt covers`. If your player doesn't show big covers, set a limit:

```bash
spotyt covers "My Playlist" --cover-max-kb 1300 --cover-max-width 1500
```

Converted covers lose a little quality. `--no-cover-jpg` keeps new covers as they are. If ffmpeg can't convert one, it also stays as it is.

From Python you choose the sizes and sources, in the order they are tried:

```python
from spotyt import CoverFinder, Pipeline

pipeline = Pipeline(covers=CoverFinder(sizes=(640, 300), sources=("spotify",)))
pipeline.update_covers(pipeline.load("My Playlist"))

cover = CoverFinder(sizes=(300,)).find(song)      # one song of playlist.songs. None if there is no cover
```

### Lyrics

New songs get lyrics from [lrclib.net](https://lrclib.net), a free site without a login. It is asked for title, artist, album and length.
You get timed lyrics, which players can show line by line, or plain ones if there are none. They are written into the MP3.

```bash
spotyt lyrics "My Playlist"                  # for songs you already have. Also with --liked-songs
spotyt lyrics "My Playlist" --lyrics plain   # or timed, best (the default), off
spotyt run "My Playlist" --lyrics off        # new songs without lyrics
```

- Lyrics that are there already stay, unless they are from `spotyt` and you want another kind now. `spotyt lyrics --lyrics off` removes only those from `spotyt`
- `--lyrics-place file` writes them next to the MP3 instead (`.lrc`, plain ones `.txt`), `both` does both
- If the video is more than 5 seconds longer or shorter than the song, the times would be wrong, so it gets plain lyrics
- The site refuses who asks too fast, so there are 2 seconds between two questions. 1000 songs take about 35 minutes or more.
  During downloads it takes no extra time
- Songs without lyrics are remembered. `--again` asks for them again

From Python: `Pipeline(lyrics=Lyrics(lyrics="timed")).add_lyrics(playlist)`.

### Volume, silence and talking

Songs from different albums are not equally loud. There are two ways to fix that:

| `--volume` | What it does | Works in |
| --- | --- | --- |
| `tags` (the default) | Only writes how loud a song is into its tags (ReplayGain, and Sound Check for Apple Music). The sound stays as it is | Players that use these tags |
| `file` | Changes the volume in the MP3: the same for the whole song, so its quiet and loud parts keep their difference | Every player |
| `off` | Nothing | |

```bash
spotyt sound "My Playlist" --preview         # measure songs you already have, change nothing. Also with --liked-songs
spotyt sound "My Playlist"                   # write the tags
spotyt sound "My Playlist" --volume file     # change the MP3s, after a question
spotyt sound "My Playlist" --trim-silence    # remove silence of more than 3 seconds at the end, 1 second stays
spotyt sound "My Playlist" --sponsorblock    # remove talking from songs that come from normal videos
spotyt sound "My Playlist" --volume off      # as they were
```

- New songs get the same with these options in `spotyt run`, `sync` and `download`. If their sound is changed, they are still converted only once
- `--volume file` and `--trim-silence` change the sound. The MP3s without the changes are kept in `unedited/`, next to `songs/`,
  so you can go back or choose other values. That needs up to twice the space. `--no-keep-unedited` doesn't keep them, and then there is no way back
- Changing songs you already have converts them once more, which costs a little quality. `tags` never does
- Songs are made louder only until their loudest moment reaches -1 dB, so some quiet ones stay a bit quieter than the others
- Volume tags from other programs are never replaced or removed. Such songs are left alone

**Talking in videos:** If YouTube has no official version of a song, you get it from a normal video or a lyrics video. Those can have talking
or other parts without music. `--sponsorblock` cuts them out, for new songs and for ones you have. Off by default.

- The users of [SponsorBlock](https://sponsor.ajay.app) mark these parts, so not every video has them. Official songs are never changed or looked up
- YouTube isn't asked. SponsorBlock only gets the start of a code made from the video's ID
- Nothing is cut if the song would be more than 5 seconds shorter than on Spotify, or if the video has another length than when it was marked
- The MP3 without the changes is kept in `unedited/` as well, and `--no-sponsorblock` brings it back
- Each song is looked up once. To look again: `--no-sponsorblock`, then `--sponsorblock`
- Such a song may only have plain lyrics, because its length didn't fit. `spotyt lyrics --lyrics timed` looks for timed ones afterwards

From Python: `Pipeline(sound=Sound(volume="file")).adjust_sound(playlist)`.

### Tags

Everything comes from Spotify. Guests are written as artists, `The Killers` are sorted under K, "2011 Remaster" and "Radio Edit" move
to the subtitle, and a song has the year it first came out if your playlist also has an older release. Each of these can be changed
or turned off, see the options that belong to `Tags` below:

```bash
spotyt run "My Playlist" --no-clean-titles --artists first --sort-names the,los,die
```

```python
from spotyt import Pipeline, Tags

pipeline = Pipeline(tags=Tags(clean_titles=False, artists="first", sort_names=("the", "los", "die")))
```

### Names and folders

All songs are in one folder and are called like their title. Songs with the same title get the artist added. `--file-names` changes that:

```bash
spotyt run "My Playlist" --file-names "{artist} - {title}"        # new songs
spotyt rename "My Playlist" --file-names "{artist}/{title}" --preview   # songs you have: only show the new names
spotyt rename "My Playlist" --file-names "{artist}/{title}"       # a folder for each artist
spotyt rename "My Playlist"                                       # back to one folder
```

| Field | What it is |
| --- | --- |
| `{title}` | Has to be in the name of the file |
| `{artist}`, `{artists}` | The first artist, or all of them |
| `{albumartist}`, `{album}` | As in the tags, so the songs of an album stay together |
| `{year}` | Of the album. If it isn't known, it is left out together with its brackets |
| `{track}` | `07`, or `2-07` if the album has several discs |
| `{genre}` | The first one |

- Jellyfin needs a folder for each album: `"{albumartist}/{album} ({year})/{track} {title}"`
- Put the pattern in quotes. Characters that files can't have, such as `?`, are left out
- Lyrics files and the MP3s in `unedited/` move along. No file is ever replaced: if a name is taken, the song gets the artist or a number added
- Songs are found again after renaming, also with another pattern, so nothing is downloaded twice

From Python: `Pipeline(files=Files(names="{artist}/{title}")).rename(playlist)`.

### Presets

A preset is several options under one name, for a certain player:

| Preset | What is different from the defaults |
| --- | --- |
| `jellyfin` | A folder for each album, and lyrics also in files next to the songs |
| `mp3-player` | The volume is changed in the MP3s, because many small players can't use volume tags. Covers are at most 640 pixels wide |
| `apple` | Plain lyrics, because Apple Music would show the times as text |

```bash
spotyt presets                                                    # what each one has
spotyt run "My Playlist" --preset jellyfin                        # new songs
spotyt run "My Playlist" --preset jellyfin --lyrics off           # what you type is used instead of the preset
spotyt rename "My Playlist" --preset jellyfin --preview           # songs you have. Also update, covers, lyrics and sound
spotyt presets --volume file --lyrics off --save-preset car       # your own. In other commands it is saved and used
spotyt presets --delete car
```

- Without a preset you get the defaults: all songs in one folder, and their sound isn't changed
- `spotyt status` shows the preset of a playlist and what is different from it. It isn't used by itself: if you leave it out later, you are asked first
- There is only one copy of your songs. To switch, use the commands above with the other preset
- `mp3-player` changes the sound of the MP3s. The ones without the change are kept in `unedited/`, see [Volume](#volume-silence-and-talking)
- Your own presets are in `~/.spotyt/presets.json`

From Python: `Pipeline(preset="jellyfin")`. Settings that you give as well are used instead: `Pipeline(preset="jellyfin", lyrics=Lyrics(lyrics="off"))`.

### Options

`spotyt options` explains everything you can change, `spotyt options "My Playlist"` also shows what a playlist was made with.
Write them behind the command, or use the same names in Python:

```bash
spotyt run "My Playlist" --quality 192K --no-lyrics-fallback
```

```python
from spotyt import CoverFinder, Download, Pipeline, Search

pipeline = Pipeline(
    search=Search(length_difference=10),
    download=Download(quality="192K", lyrics_fallback=False, speed_limit=None),   # None is "none" in the command
    covers=CoverFinder(sizes=(640, 300)),
    login_folder="~/.spotyt")                                                     # where the logins are saved
```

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

The options with a * change how the songs turn out, so `spotyt` remembers them for each playlist (in `out/.options`). If you use
others later, it asks before it does anything, because new songs wouldn't match the ones you have. To answer in advance, for example in
scripts: `--same-options` uses the ones from last time, `--yes` the new ones. In Python, `Pipeline(on_other_options=...)` decides.

- Shorter waits and higher speeds make it more likely that YouTube blocks you
- Songs that are already downloaded stay as they are, also with another `quality`
- Other search options only change something after a new search: `spotyt run "My Playlist" --fresh`

## 🔧 Advanced Configuration

### Debug Logging

```bash
spotyt run "Playlist" --debug     # detailed messages
spotyt run "Playlist" --quiet     # only warnings and errors
spotyt menu --debug                # the menu with detailed messages
```

All messages also go to `logs/spotyt.log`. Debug messages are only saved with `--debug`.

### Threading Configuration
```bash
spotyt run "Playlist" -t 0        # one song at a time (safer, slower)
spotyt run "Playlist" -t 6        # 6 songs at the same time (default: 3)
```

**Note**: The threading system includes race condition fixes for reliable concurrent downloads.

### yt-dlp Configuration
The application uses optimized yt-dlp settings to handle YouTube's anti-bot detection and DRM restrictions:

```bash
# Current yt-dlp configuration (automatically applied):
--audio-format mp3                    # Extract MP3 audio
--audio-quality 0                     # Best available quality
--sleep-interval 5                    # 5 seconds between downloads
--max-sleep-interval 15               # Random delays up to 15 seconds
--limit-rate 1M                       # 1MB/s bandwidth limit (appears human-like)
--concurrent-fragments 2              # Limit fragments per video (less aggressive)
--js-runtimes node                    # Node.js runs YouTube's JavaScript challenges
```

**Anti-blocking features**:
- **Default YouTube clients** - yt-dlp picks the clients that currently work
- **Human-like timing** - Random delays and bandwidth limiting
- **Thread-safe downloads** - Custom filenames prevent race conditions
- **Changing user agents** - yt-dlp picks a recent Chrome version for every song

### 🤖 When YouTube blocks downloads

YouTube allows about 300 videos an hour without a login. A song takes about 4 requests, so after the first 50 songs
a new one starts every 10 to 20 seconds, no matter how many threads there are. That is about 240 songs an hour.

These count as a block:
- "Sign in to confirm you're not a bot", or a captcha
- "rate-limited by YouTube", or HTTP error 429
- HTTP error 403 for several videos in a row. A single one is tried again once

What happens then:
1. No thread starts another song. Running downloads finish
2. After about 2 minutes one song is tried. If it works, the others continue
3. If YouTube blocks again soon, the next pauses are about 5 and 15 minutes. After 10 songs without a block it starts with 2 minutes again
4. If the last pause didn't help either, the run saves everything and stops. Run the same command again a few hours later to continue

With `--keep-trying`, step 4 is different: about every hour one song is tried, and the others continue as soon as one works:
```bash
spotyt run "My Playlist" --keep-trying     # also: spotyt download
```

The song that was blocked is tried again with the same video, and the block doesn't count as its failure.
Songs that failed 3 times or more for other reasons, and at least 80% of the time, are skipped.

Each run ends with a summary, to see if other settings work better:
```
YouTube: 296 of 300 videos downloaded in 1:09:12, 260 videos per hour
Refused by YouTube: bot check: 2. The first was video 187. Waited because of it: 4:05
```

## 📋 Requirements

- **Python 3.11+**
- **Node.js** - Used by yt-dlp for YouTube downloads
- **ffmpeg** - Used by yt-dlp to make MP3s
- **yt-dlp** (2026.12.6 or newer) - YouTube audio extraction
- **Spotify API credentials** - Developer account required
- **YouTube Music API** - Searching needs no login. Optional: `ytmusicapi browser --file headers_auth.json`

### Python Dependencies
```bash
pip install -e .                    # or only the dependencies: pip install -r requirements.txt
```

Key packages: `spotipy`, `ytmusicapi`, `yt-dlp`, `mutagen`, `requests`, `google-api-python-client`, `google-auth-oauthlib`

## 📁 Project Architecture

### Main Components
Everything is built on the `spotyt` library, and each part on top of it can be removed without affecting the rest:

- `spotyt/pipeline.py` - **`Pipeline`**: the four steps and the files they use
- `spotyt/cli/main.py` - The `spotyt` command
- `spotyt/cli/menu.py` - The menu, opened by `spotyt` without arguments

### Processing Pipeline
1. **export** - Save the songs of a Spotify playlist as JSON
2. **search** - Find the YouTube Music video of each song
3. **download** - Download, tag and add artwork, with threading and fallback logic
4. **push** - Create a YouTube playlist (optional)

### Library Structure
- `spotyt/models.py` - `Playlist`: name, songs and file locations
- `spotyt/spotify/` - Spotify Web API integration
- `spotyt/youtube/` - YouTube Music search, matching, and the login for playlists
- `spotyt/download/` - Downloads with yt-dlp: threads, one song, pace and pauses
- `spotyt/store.py` - The JSON file and the download state of each song
- `spotyt/audio/` - Tags, artwork, song filenames and checks of MP3s on disk
- `spotyt/songs.py` - Checks the songs of a JSON file when it is loaded
- `spotyt/names.py`, `spotyt/locks.py`, `spotyt/logins.py`, `spotyt/threads.py` - Names of the files, one run at a time, saved logins, stopping
- `spotyt/config.py`, `spotyt/errors.py`, `spotyt/log.py` - Settings, errors and logging
- `tools/` - Helpers for checking and repairing earlier runs

### Enhanced JSON Structure
The enriched JSON files now include persistent download state tracking for intelligent retry and resume functionality:

```json
[
  {
    "spotify": { "name": "Song", "artists": ["Artist"], ... },
    "youtube": { "id": {"videoId": "abc123"}, ... },
    "download_state": {
      "status": "pending",           // pending, completed, failed, skipped
      "attempt_count": 0,            // Total download attempts
      "failure_count": 0,            // Number of failures
      "last_error": null,            // Why it failed the last time
      "file_path": null,             // Downloaded file location
      "completed_at": null           // Success timestamp
    }
  }
]
```

**Backward Compatibility**: All existing JSON files work unchanged - missing fields use safe defaults.
If you edit a file and a song can't be used, the error says which one, and the file is left alone.
Songs whose search failed have `"search_failed": true` and are searched again by the next download.

### YouTube API Strategy - Quota Optimization

The application uses a **hybrid YouTube API architecture** that minimizes costly YouTube Data API v3 quota usage:

**🎯 Smart API Usage:**
- **YouTube Music API**: Primary search engine (unlimited, no quota costs)
- **YouTube Data API v3**: Only for playlist creation (~100 units per playlist)
- **yt-dlp**: Audio downloading (bypasses all API quotas)

**💰 Quota Savings:**
- **Traditional approach**: ~22,000 units per 150-track playlist
- **Our architecture**: ~7,500 units per playlist (**66% reduction**)
- **Result**: Process 3x more playlists with same daily quota

## ❤️ Liked Songs Processing

Export and process your complete Spotify liked songs library with automatic organization:

### Features
- **Complete Library Export** - Access all your liked songs via Spotify API
- **Date-Based Organization** - Automatic folder creation: `liked_songs_DD-MM-YY/`
- **Test Limiting** - Process subset of songs for testing: `--limit 10`. They get files of their own (`liked_songs_DD-MM-YY_first_10`)
- **Full Pipeline Support** - Works with all existing download and processing features
- **Resume Capability** - Interrupted processing can be resumed from where it stopped

### Usage Examples

```bash
spotyt run --liked-songs --limit 10     # test with the 10 newest
spotyt run --liked-songs                # the complete library
```

**Output Structure**:
```
out/
├── liked_songs_05-09-25/
│   └── liked_songs_05-09-25.json          # Exported tracks
├── liked_songs_05-09-25-enriched.json     # With YouTube matches  
songs/
└── liked_songs_05-09-25/                  # Downloaded MP3 files
    ├── Song1.mp3
    ├── Song2.mp3
    └── ...
```

**Authentication**: 
- Requires `user-library-read` scope (automatic OAuth re-authentication)
- Same Spotify credentials as playlist processing
- No additional setup required

This design prioritizes **cost efficiency** and **rate limit resilience** while maintaining full functionality.

## 🔧 Setup & Configuration

### 1. Spotify API Setup
1. Create app at [Spotify Developer Dashboard](https://developer.spotify.com/)
2. Get Client ID and Client Secret
3. Create `.env` file:
   ```
   SPOTIPY_CLIENT_ID=your_client_id
   SPOTIPY_CLIENT_SECRET=your_client_secret
   SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback  # the same as in your Spotify app
   ```
   It has to be an address on this computer with a port, so that the browser can finish the login.
4. Keep it private: `chmod 600 .env`

### 2. YouTube Setup (Optional)
Required only for playlist creation; searching and downloading need no login:
1. Enable YouTube Data API v3 
2. Create an OAuth client ID
3. Add `YT_CLIENT_ID`, `YT_CLIENT_SECRET` and `YT_REDIRECT_URI` to `.env`

### Saved logins
Logins are kept in `~/.spotyt/`, readable only by you. Delete a file there to log in again.
A Spotify login of an earlier version (`.cache` in the project) is copied there once. For YouTube you log in once more;
the old `token.pickle` is no longer used and can be deleted.

### 3. Directory Structure
The application creates:
```
project/
├── out/           # JSON exports and enriched data
├── songs/         # Downloaded MP3 files with metadata
├── logs/          # Debug and application logs
└── old_scripts/   # Automatic backups of modified files
```

### 4. Utility Tools
The project includes several utility scripts for advanced users:

#### **Resume & Recovery System**
```bash
# In these commands, songs/ is the folder holding that playlist's MP3s
# Interactive JSON-MP3 sync with dry-run mode
python tools/json_sync.py

# Batch sync for automation (with exit codes)
python tools/json_sync_batch.py out/enriched.json songs/ [--dry-run]

# Then download what's missing: choose "Continue an earlier run"
spotyt
```

**Resume System Features:**
- **🔍 Smart Detection** - Scans songs directory and compares with JSON state
- **🔧 State Synchronization** - Updates JSON to reflect actual file status  
- **💾 Safe Operation** - Creates automatic backups before modifications
- **🛡️ Corruption Detection** - Identifies and marks corrupted files for re-download
- **🎯 Resume** - Downloads only missing or unusable tracks and finishes incomplete tagging
- **♻️ Re-download a song** - Delete its MP3 and run the download again
- **📊 Detailed Reports** - Shows exactly what needs to be downloaded

#### **URL Extraction Tool**
```bash
# Extract YouTube URLs from enriched JSON (for external tools)
python tools/json_cleaner.py
```

This utility converts enriched JSON files to plain text lists of YouTube URLs, useful for:
- External downloaders or tools
- Batch processing with other applications
- Manual verification of matched videos

#### **Common Use Cases**
```bash
# Resume interrupted download
spotyt run "My Playlist"

# Check what's missing without downloading
python tools/json_sync_batch.py out/enriched.json songs/ --dry-run

# Fix JSON after manually moving/deleting files
python tools/json_sync.py  # Interactive mode with prompts
```

## 🐛 Troubleshooting

### Common Issues

**"Rate limiting" errors**: 
- Use `--debug` flag to see detailed API calls
- Reduce thread count with `-t 1` or `-t 2`

**"Empty file" or DRM errors**:
- Make sure Node.js is installed and yt-dlp is up to date
- If you see `Some tv client https formats have been skipped as they are DRM protected`, yt-dlp skipped those formats and uses other ones
- Update yt-dlp if issues persist: `pip install -U "yt-dlp[default]"`

**Missing metadata on some files**:
- Check logs for specific song failures
- Some songs may be unavailable or region-blocked

**Threading issues**:
- The race condition fixes ensure reliable concurrent processing

**"YouTube blocks us"**:
- All downloads wait and continue by themselves. If that doesn't help, the run stops: run the same command again a few hours later
- If it happens often, use fewer free songs and a slower pace, for example `Download(free_songs=0, pace=(15, 30))`
- If it happens with the first song, update yt-dlp: `pip install -U "yt-dlp[default]"`

**Failed songs**:
- The next run tries them again. The state of each song is in the JSON file

**Resume Interrupted Downloads**:
- **Easiest way** - run the same `spotyt run` command again, or choose "Continue an earlier run" in the menu
- **Refresh instead** - `--fresh` exports and searches again to pick up new songs; downloaded songs are still skipped
- **Automatic detection** - Resume utilities detect missing/corrupted files
- **Perfect synchronization** - JSON state updated to match actual files
- Use resume utilities when downloads are interrupted or files are accidentally deleted
- Files in the songs folder that aren't certainly this program's are never replaced. The song then gets another name (`Title - Artist.mp3`)
- Ctrl+C also ends yt-dlp. After `kill -9`, a yt-dlp that was running can finish its current file first; its result is thrown away

**"No video, or it failed too often"**:
- A video is only used if its title fits, and the artist or the length as well. No song is better than a wrong one
- Being offline doesn't count as a failure of the song, so the next run tries it again

**Liked songs authentication issues**:
- Re-authentication automatically triggered when scope changes
- If prompted, approve "Access your saved music" permission  
- Existing tokens are updated automatically
- Use `--debug` flag to see detailed thread lifecycle information

### Debug Information
```bash
# View recent logs
tail -f logs/spotyt.log

# Run with maximum debugging  
spotyt run "My Playlist" --debug

# Check specific component
spotyt download "My Playlist" --debug -t 1
```

## 🎯 Recent Improvements

- ✅ **YouTube DRM Protection Bypass** - Uses yt-dlp's default YouTube clients with Node.js
- ✅ **Threading Race Condition Fixes** - Resolved metadata cross-contamination issues
- ✅ **Centralized Logging System** - Thread-safe logging with configurable levels
- ✅ **Enhanced Debug Capabilities** - Comprehensive troubleshooting information
- ✅ **CLI Standardization** - Consistent `--debug` and `--quiet` flags across all scripts
- ✅ **Anti-Bot Detection** - Optimized yt-dlp configuration with human-like behavior patterns

## 📊 Performance

- **Sequential processing**: ~2-3 seconds per song
- **Multi-threaded (3-6 threads)**: ~0.5-1 seconds per song  
- **Thread-safe operations**: No metadata corruption with concurrent downloads
- **Memory efficient**: Streaming processing for large playlists

## 🤝 Contributing

1. Follow the file modification policy in `CONTRIBUTING.md`
2. Use the centralized logging system for all debug output
3. Test threading scenarios with the debug flags
4. Archive files before modifications (automatic backup system)

---

**Need help?** Run `spotyt --help` or `spotyt run --help` or enable debug logging with `--debug` to see detailed operation information.