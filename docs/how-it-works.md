# How it works

For developers: how a song gets from Spotify to an MP3 or a YouTube playlist, how the code is divided, and what the JSON files look like.
To contribute, start with [CONTRIBUTING.md](../CONTRIBUTING.md). Tests and fitness functions are explained in
[tests/README.md](../tests/README.md). To use spotyt from Python, see [Python](python.md).

## The steps

`Pipeline` in `spotyt/pipeline.py` has one method per step. `spotyt run` does the first three.

| Step | What it does | Result |
| --- | --- | --- |
| `export` | Reads the songs of a playlist from Spotify | `out/NAME.json` |
| `search` | Finds a video for each song on YouTube Music | `out/NAME-enriched.json` |
| `download` | Downloads what is missing, with tags, cover and lyrics | `songs/NAME/*.mp3`, and the state of each song in the enriched file |
| `push` | Creates a playlist on YouTube from the videos | A playlist in your YouTube account |

A complete export of the liked songs is in a folder of its own: `out/liked_songs_DD-MM-YY/liked_songs_DD-MM-YY.json`.

The other methods work on earlier runs: `sync` in `spotyt/sync.py` adds new songs from Spotify, and `spotyt/upkeep.py` changes or checks
songs that are already there. See [Songs you already have](library.md).

### One song during the download

1. `download/pool.py` chooses a file name for every song and starts the threads.
2. `download/worker.py` looks at the MP3 on disk. If it is this song and complete, nothing else happens.
3. It waits for its turn (see [The pace](#the-pace)), and `download/ytdlp.py` runs yt-dlp in a temporary folder.
4. Still in that folder, the sound is changed if that is wanted, and all tags except the cover are written.
5. The finished MP3 is moved to the songs. A file that could be something else is never replaced.
6. The main thread adds the cover and the lyrics, then saves the enriched file.

Because of the temporary folder, there is never half a song in `songs/`, and a file there says which song it is.

If a video doesn't work, `worker.py` looks for a lyrics video of the song with yt-dlp (`lyrics-fallback`). Its title needs "lyric", and has to
fit the song and the artist. The length can differ by up to 30 seconds. This isn't done for private videos, connection problems or blocks.

## Structure

The library never prints, asks questions or ends the program. It uses the logger and raises a `SpotytError` (`spotyt/errors.py`).
One failed song isn't an error, it is counted in the result. Only `spotyt/cli/` prints and asks.

### Who may import whom

`tests/fitness/test_architecture.py` checks these rules:

| Layer | Where | May import | Outside libraries only it may use |
| --- | --- | --- | --- |
| core | Files directly in `spotyt/`, except those of pipeline | Only core | |
| spotify | `spotyt/spotify/` | core | `spotipy` |
| youtube | `spotyt/youtube/` | core | `ytmusicapi`, `googleapiclient`, `google_auth_oauthlib` |
| audio | `spotyt/audio/` | core | `mutagen`, `requests` |
| download | `spotyt/download/` | core, audio | |
| pipeline | `__init__.py`, `pipeline.py`, `sync.py`, `upkeep.py` | All of the above | |
| cli, tools | `spotyt/cli/`, `tools/` | Everything | |

```text
cli, tools
    |
pipeline
    |--- spotify ------------|
    |--- youtube ------------|--- core
    |--- download --- audio -|
```

- Nothing in the library imports `cli` or `tools`, and there are no import cycles.
- Only `download/ytdlp.py` runs yt-dlp.
- The libraries for Spotify, Google, YouTube Music and web requests are loaded when a step needs them, so the command starts quickly.
- Importing a module prints nothing and creates no files.

`tests/fitness/test_debt.py` has limits for the size of files and functions, among others. When files move, update
`tests/support/modules.py`: the tests find each part there.

### Where to find what

**Core**

| Files | What they do |
| --- | --- |
| `models.py` | `Playlist`: its name, songs and where its files are |
| `settings.py`, `options.py`, `presets.py` | The settings with their defaults, how they are written in the command, and groups of them |
| `config.py` | Folders, number of threads, where logins are |
| `store.py`, `songs.py` | Save the JSON and the download state. Check and complete a JSON file when it is loaded |
| `earlier.py` | Finds and reads the files of earlier runs |
| `names.py`, `remembered.py`, `undo.py` | Which playlist owns a name, which options its songs were made with, what an update changed |
| `recognize.py` | Compares recordings, titles and artists |
| `locks.py`, `threads.py` | One run at a time for the same files. Threads that can be stopped |
| `logins.py`, `log.py`, `errors.py` | Private login files, logging, the kinds of errors |

**Spotify and YouTube**

| Files | What they do |
| --- | --- |
| `spotify/finder.py`, `playlists.py` | Which playlist the user means, and the list of all playlists |
| `spotify/tracks.py`, `details.py`, `api.py` | Songs, extras such as genres, and reading long lists page by page |
| `youtube/music.py` | Requests to YouTube Music |
| `youtube/matching.py`, `candidates.py`, `sounds.py` | All songs of a search, which video is the right one, comparing Greek and Cyrillic with Latin letters |
| `youtube/playlists.py` | Creates playlists |
| `spotify/auth.py`, `youtube/auth.py` | Logins |

**Download and audio**

| Files | What they do |
| --- | --- |
| `download/pool.py`, `worker.py` | All songs, and one song |
| `download/ytdlp.py`, `process.py` | The yt-dlp command, and ending it together with everything it started |
| `download/pace.py`, `botguard.py`, `report.py` | Waiting, recognizing blocks, the summary after a run |
| `audio/files.py`, `filenames.py`, `rename.py` | Is this MP3 this song, what it is called, giving it another name |
| `audio/tags.py`, `tagger.py`, `retag.py`, `versions.py`, `originals.py` | What the tags are, writing and updating them, versions of songs and albums |
| `audio/covers.py`, `images.py`, `artwork.py`, `recover.py` | Finding covers, converting them, putting them into MP3s, taking them back |
| `audio/lrclib.py`, `lyrics.py` | Finding and writing lyrics |
| `audio/sound.py`, `loudness.py`, `volume.py`, `sponsorblock.py` | Volume, silence and talking |
| `audio/check.py` | Looks for broken and wrong MP3s |

**Command line**

| Files | What they do |
| --- | --- |
| `cli/main.py`, `menu.py` | The `spotyt` command and its menu |
| `cli/options.py`, `update.py`, `sound.py`, `common.py` | Options and presets, the questions before changing songs, and what the command and the menu both show |

## The JSON files

Both files are a list with one entry per song, in the order of the playlist. The exported file has only the Spotify data, which is
the part under `"spotify"` below. In the enriched file a song looks like this (all values are made up):

```json
{
  "spotify": {
    "name": "Paper Boats",
    "artists": ["The Example Band", "Guest Singer"],
    "album": "Harbour Lights",
    "release_date": "2014-05-02",
    "cover_url": "https://i.scdn.co/image/0123456789abcdef",
    "album_id": "exampleAlbumId",
    "album_artists": ["The Example Band"],
    "album_type": "album",
    "album_tracks": 11,
    "explicit": false,
    "track_number": 3,
    "disc_number": 1,
    "duration_ms": 214000,
    "spotify_url": "https://open.spotify.com/track/exampleTrackId",
    "id": "exampleTrackId",
    "isrc": "XXABC1400003",
    "artist_ids": ["exampleArtistId1", "exampleArtistId2"],
    "added_at": "2024-03-09T18:21:07Z",
    "genres": ["indie pop"],
    "disc_tracks": 11,
    "disc_total": 1
  },
  "youtube": {
    "kind": "youtube#searchResult",
    "etag": "ytmusic_abcdefghijk",
    "id": {"kind": "youtube#video", "videoId": "abcdefghijk"},
    "snippet": {
      "publishedAt": "2024-01-01T00:00:00Z",
      "channelId": "exampleChannelId",
      "title": "Paper Boats",
      "description": "Provided by YouTube Music API - Paper Boats",
      "thumbnails": {
        "default": {"url": "https://lh3.googleusercontent.com/example", "width": 60, "height": 60}
      },
      "channelTitle": "The Example Band - Topic",
      "liveBroadcastContent": "none",
      "publishTime": "2024-01-01T00:00:00Z"
    },
    "match": {"found_by": "song", "duration_seconds": 214, "explicit": false, "doubts": []}
  },
  "download_state": {
    "status": "completed",
    "attempt_count": 1,
    "failure_count": 0,
    "last_error": null,
    "last_attempt": "2026-05-01 20:14:33",
    "file_path": "/music/songs/My_Playlist/Paper Boats.mp3",
    "file_size": 7340032,
    "completed_at": "2026-05-01 20:14:33"
  }
}
```

### `spotify`

- `genres`, `disc_tracks` and `disc_total` need more requests. They can be missing if Spotify didn't answer, or if `details` is off.
- Spotify only has genres for artists. A song gets those of its first artist who has some.
- A song without an ISRC or an ID, such as your own file on Spotify, is recognized by its name, artists, album and length.

### `youtube`

`null` if no video was found. The format is that of the YouTube Data API, although the data is from YouTube Music: `to_youtube_format()`
in `youtube/matching.py` converts it. `etag` and the two dates are made up, because YouTube Music doesn't send them.

`match` says how sure the search was:

| Field | Meaning |
| --- | --- |
| `found_by` | `song`, `isrc` or `video` (a normal video, which anyone can upload) |
| `duration_seconds`, `explicit` | What YouTube Music says about the video. Can be `null` |
| `doubts` | What doesn't fit: `length`, `title`, `artist`, `version` |

### `download_state`

| Field | Meaning |
| --- | --- |
| `status` | `pending`, `completed`, `failed`, or `skipped` if it failed too often |
| `attempt_count`, `failure_count` | Only attempts that say something about the song. Blocks and connection problems don't count |
| `last_error`, `last_attempt` | Why it failed, and when the state last changed because of the download |
| `file_path`, `file_size`, `completed_at` | The MP3 |
| `replacement_video_id` | Only there if a lyrics video was downloaded instead. `push` uses it too |

### Next to these three

- `"search_failed": true`: YouTube Music didn't answer. The next download searches the song again.
- `"lyrics"`: `none`, `instrumental`, or `plain` if there are no timed ones. Then the next run doesn't ask for them again.

### Editing a file by hand

`load_songs()` in `spotyt/songs.py` completes missing fields. If a song can't be used, the error says which one and why, and the file is left
alone. In an enriched file you can add a song with only its Spotify data: the next download searches it.

### Other files in `out/`

| File | What is in it |
| --- | --- |
| `.playlists` | Which Spotify playlist a file name belongs to, and what was typed to choose it |
| `.options` | The options that the songs of each playlist were made with |
| `.undo/` | What the last 10 updates of each playlist changed |
| `.NAME.lock` | Only there while a run uses the file |

## How a run continues

`run` looks for the enriched file of the playlist. If there is one, it skips the export and the search, and only downloads. So songs added on
Spotify since then are not included: that is what `sync` is for. `--fresh` exports and searches again, and keeps the MP3s.

**The MP3 on disk decides**, not the JSON. `check_song_file()` in `audio/files.py` compares its tags with the Spotify link, the ISRC, or the
ID for songs without a link:

| Result | What happens |
| --- | --- |
| This song, with a cover | Skipped, whatever the JSON says |
| This song, without a cover | Only the cover and the lyrics are added |
| No tags | Used only if the JSON says that the song was downloaded to this file with exactly this size. Then it is tagged |
| Another song, or unknown | Kept. This song gets another name, such as `Title - Artist` |
| Unreadable | Replaced only if the JSON says that it was saved there for this song. Otherwise kept |
| Missing | Downloaded |

This only looks at the tags. It doesn't notice an MP3 that has the right tags but ends too early. `spotyt check` finds those
if they are broken, or more than 30 seconds shorter than the song.

**A song that keeps failing** is left out once it had 3 attempts and at least 80% of them failed. A new search resets this
(`spotyt run --fresh` or `spotyt search`). `spotyt search --missing` doesn't.

**Stopping is safe at any time:**

- The enriched file is saved after every download, and also after Ctrl+C. It is written to a temporary file first, then renamed.
- If the program is killed, the next run removes its temporary folders and files.
- A replacement video is also noted in the MP3 (`SPOTYT_REPLACEMENT`), in case the JSON wasn't saved anymore.
- Two runs can't use the same files at once. If another run changed the enriched file since it was loaded, that is an error.

During downloads, `SongTexts` in `store.py` only turns songs into text again if their download state changed, so that saving is fast in long
playlists. It doesn't notice other changes, which is why the last save is always a full one.

## How a video is chosen

`_find_video()` in `youtube/matching.py` searches for the first artist and the title, without endings such as "2011 Remaster". The first
answer that is good enough wins:

1. **The best official song.** The first 5 results are compared. The title has to fit, and the artist or the length too. Songs that differ by
   more than 30 seconds are out. It is used right away if there are no doubts: same length (5 seconds), title, artist and version.
   If there are doubts, any other song found that fits in every way is used instead.
2. **The exact recording**, with a search for the ISRC. YouTube returns unrelated songs if it doesn't know the ISRC, so the first result still
   has to have the right length, and the right title or artist.
3. **A normal video**, if title, artist and length all fit and it isn't a cover, karaoke, live or changed version. The artist's own channel
   comes first.
4. **The best official song after all**, if there is only one doubt.
5. Otherwise the song has no video.

If the song from step 1 is the clean version and Spotify has the explicit one, or the other way round, the ISRC is tried to find the right one.
What counts as wrong depends on the option `explicit`.

Titles in different alphabets are compared by how they sound (Greek and Cyrillic). For others, such as Japanese, the length has to fit as well.
The rules are in `youtube/candidates.py`. The numbers can be changed, see [Options](options.md).

## Why YouTube Music for searching

Three different ways lead to YouTube, each for what it is good at:

| Used for | With | Login | Quota |
| --- | --- | --- | --- |
| Searching | YouTube Music (`ytmusicapi`) | Not needed | None |
| Downloading | `yt-dlp` | Not used | None, but YouTube blocks too many requests |
| Creating playlists | YouTube Data API (`google-api-python-client`) | Your YouTube account | A daily one |

The YouTube Data API has a daily quota that every request uses up. Searching thousands of songs with it would need far more than one day allows.
YouTube Music has no such quota. It also lists official songs separately from videos, with their artists and length, and can be searched by ISRC.

So only `push` uses the Data API: one request for the playlist, and one for each video. If the quota runs out, `push` stops and says how many
videos are left. It can't continue a playlist that is half full: the next `push` creates a new one.

All search threads share a pause of 0.1 seconds between two requests (`search-pause`).

## The pace

YouTube blocks who asks for too much. All threads share one `Pace` (`download/pace.py`), because YouTube sees them as one. More threads don't
make a long run faster.

- The first 50 songs start 1 to 4 seconds apart. After that it is 10 to 20 seconds. A song takes 4 requests, so this is about 240 songs and
  960 requests an hour on average. YouTube allows about 1000.
- yt-dlp also waits 5 to 15 seconds before each download, and downloads with 1 MB per second at most.

`why_refused()` in `download/botguard.py` recognizes a block in the messages of yt-dlp: a bot check, a captcha, a rate limit or HTTP 429. Then:

1. All threads wait: 2 minutes the first time, then 5, then 15, each up to 20% shorter or longer.
2. One song is tried alone. If it works, the others continue, and after 10 songs that work the pauses start with 2 minutes again.
3. If YouTube still refuses after the longest pause, the run stops with `YouTubeBlocked`. With `retry-every` or `--keep-trying` it tries one
   song now and then instead, until it works.

The blocked song is tried again with the same video. A block never counts against a song, and never leads to a lyrics video.

HTTP 403 can also be about one video. It is tried once more. Three in a row, from at least two videos, count as a block.

After each run, `download/report.py` logs how many videos were downloaded per hour, how often YouTube refused, and how long the run waited
because of it. What to do about blocks: [Troubleshooting](troubleshooting.md).
