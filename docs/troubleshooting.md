# Troubleshooting

What the messages of `spotyt` mean and what to do about them. Look for the text you see on your screen.

## First steps

Most problems are solved by running the same command again:

```bash
spotyt run "My Playlist"
```

It continues where the last run ended. Songs that are already there are skipped, failed ones are tried again.
Ctrl+C is safe at any time: what is downloaded is kept.

For your liked songs, write `--liked-songs` instead of the name. That works everywhere on this page except with `push`.

If many songs fail, update the two programs that depend on YouTube:

```bash
pip install -U "yt-dlp[default]" ytmusicapi
```

## The end of a run

```
Downloaded: 95, already there: 0, failed: 3
No video, or it failed too often: 2
Downloaded without tags: 1
```

| Message | Meaning | What to do |
|---|---|---|
| `failed` | The download didn't work this time | Run the same command again |
| `No video, or it failed too often` | There is nothing to download, or the song is no longer tried | See [Songs that are missing](#songs-that-are-missing) |
| `Downloaded without tags` | The MP3 is there, but its cover or tags couldn't be added | Run the same command again, it adds what is missing |

Runs that requested videos also show how that went:

```
YouTube: 296 of 300 videos downloaded in 1:09:12, 260 videos per hour
Refused by YouTube: bot check: 2. The first was video 187. Waited because of it: 4:05
```

The second line is only there if YouTube refused something. It helps to see if a slower pace works better.

## When YouTube blocks downloads

```
YouTube blocks us (bot check). All downloads wait for 2:07, then one song is tried
```

You don't have to do anything. Running downloads finish, no new ones start, and after the pause one song is tried alone. If it works,
the others continue. The blocked song is tried again with the same video, and the block doesn't count as its failure.

The reason is in the brackets:

- `bot check`: YouTube wants to know if you are a bot, or shows a captcha
- `too many requests`: YouTube says so, or answers with error 429
- `403`: YouTube refused three times in a row, for more than one video. A single 403 can be about the video, so that is only tried once more

The pauses are about 2, 5 and 15 minutes. After 10 downloads that work, they start with 2 minutes again.
If YouTube still blocks after the last one, the run saves everything and stops:

```
YouTube blocks the downloads (bot check), also after the longest pause. Try again in a few hours, the next run continues from here
```

### Keep trying instead of stopping

For long playlists, for example overnight:

```bash
spotyt run "My Playlist" --keep-trying
```

After the last pause, one song is tried about every hour. As soon as one works, the others continue.
`--retry-every SECONDS` does the same with another time.

### If it happens often

Go slower from the start:

```bash
spotyt run "My Playlist" --free-songs 0 --pace 15-30
```

`--pace` is the time between the starts of two songs, `--free-songs` how many songs start faster than that.
These two are not remembered, so write them each time or save them in a preset, see [Options](options.md).

- Fewer threads don't help. All threads share the same pace
- Two runs at the same time don't know about each other, so together they are twice as fast. Run one after the other
- If the very first song is blocked, update yt-dlp

## Why it takes so long

The waiting is on purpose, so that YouTube doesn't block you. The first 50 songs start 1 to 4 seconds apart, the others 10 to 20 seconds.
That is at most about 240 songs an hour, or about 4 hours for 1000 songs, also with more threads.

Each download also waits 5 to 15 seconds and is limited to 1 MB per second. All of this can be changed, see [Options](options.md),
but faster runs are blocked more easily.

## Songs that are missing

Search the log for the title of the song, or look at the song in `out/NAME-enriched.json`. Its `download_state` has the
`last_error`. `spotyt status "My Playlist"` shows the `NAME` of the files.

### No video was found

```
None of the 10 videos found is this song
No results found
Skipped: Missing YouTube metadata - Song Title
```

A video is only used if it fits well enough: its title, and the artist or the length. No song is better than a wrong one. `run` doesn't
search these songs again. To do that, and then download what was found:

```bash
spotyt search "My Playlist" --missing
spotyt run "My Playlist"
```

You can allow bigger differences in the length, in seconds. That finds more songs, and more wrong ones:

```bash
spotyt search "My Playlist" --missing --length-difference 10 --max-length-difference 60
```

If you know the right video, [choose it yourself](#choose-the-video-yourself).

### It failed too often

```
Skipped: Problem song (3/3 failures)
```

After 3 attempts, a song that failed at least 80% of the time is no longer tried. To give all songs a new chance:

```bash
spotyt run "My Playlist" --fresh
```

This exports and searches again. Songs you have are kept. For a single song, set `attempt_count` and `failure_count` in its
`download_state` to 0 instead, while no run is active.

Don't use `--fresh` for this with your liked songs. Their folder is named after the day of the export, so on another day everything
is downloaded again into a new folder. Change the numbers instead.

### It is only there once

```
Same song as Song Title, only from another album: Song Title - Artist
```

The playlist has the song from several albums, and one download is enough. `--duplicates keep` downloads all of them,
see [Your library](library.md).

### Songs that are new on Spotify

`run` continues with the songs of the last export. To get newer ones:

```bash
spotyt sync "My Playlist"
```

### The song has another file name

If two songs have the same title, or there is already a file that doesn't belong to the song, the new one is called
`Title - Artist.mp3`. Files that `spotyt` doesn't recognize are never replaced.

## Songs that are wrong or broken

```bash
spotyt check "My Playlist"
```

This plays every MP3 without sound and changes nothing. It shows:

- `broken`: the MP3 can't be read, or it ends too early. Delete it and run `spotyt run` again
- `wrong length`: it is over 30 seconds longer or shorter than on Spotify. It can be another version, or a video with an intro. Listen to it

A wrong song with the right length isn't noticed.

`run` skips every MP3 that has the tags of the song and a cover, even if the music is wrong or cut off. So delete the file first.

### Choose the video yourself

1. Make sure that no run is active. It would overwrite your change
2. Delete the wrong MP3, and the `.lrc` or `.txt` file next to it if there is one
3. Open `out/NAME-enriched.json`, find the song and change the `videoId`. It is the part after `watch?v=` in the address of the video.
   If the song has no video (`"youtube": null`), write:

   ```json
   "youtube": {"id": {"videoId": "VIDEO_ID"}},
   ```

   Remove `"search_failed": true` if the song has it, otherwise it is searched again. If the song is in the playlist twice, change both
4. Run `spotyt run "My Playlist"` again

`--fresh` searches all songs again, so it can replace your choice in the JSON. The MP3 stays.

### Lyrics videos instead of the song

If the video of a song doesn't work, a lyrics video of it is used. It has to be about as long as the song (30 seconds more or less).
Those songs have a `replacement_video_id` in their `download_state`. To turn this off, use `--no-lyrics-fallback`.

## Messages while downloading

| Message | Meaning | What to do |
|---|---|---|
| `Not installed, but needed for downloads: ...` | yt-dlp, ffmpeg or Node.js is missing | Install it, see [Setup](setup.md) |
| `No connection to YouTube, or no space left` | Your connection or drive, not the song. It doesn't count as a failure | Fix it and run again |
| `Download timeout (300 seconds)` | The download took too long. This counts as a failure | On slow connections use `--timeout 900` |
| `Video unavailable detected` | The video was removed or isn't available for you. A lyrics video is tried | Nothing, or choose another video |
| `Video is private` | Nobody else can see it. No lyrics video is tried | Choose another video |
| `Empty file download - likely DRM or format extraction issue` | YouTube sent nothing usable | Update yt-dlp, check that `node --version` works |
| `YouTube DRM warning detected (TV client formats skipped)` | yt-dlp left out some formats | Nothing, if the song is downloaded |
| `YouTube SABR streaming detected` | Some formats may be missing | Nothing, if the song is downloaded |
| `Unknown yt-dlp failure: ...` | Something else, in yt-dlp's own words | Read the text after it. Update yt-dlp if many songs have it |
| `Something else created ... It was kept` | Another program made a file with this name meanwhile | Run again, the song gets another name |

## Messages while searching

| Message | Meaning | What to do |
|---|---|---|
| `YouTube Music search failed for ...` | This search didn't work | Nothing, the next `run` searches the song again |
| `YouTube Music API quota exceeded or rate limited` | Too many searches at once | Slow down with `--search-pause 1` |
| `10 searches in a row found no official song` | YouTube Music probably changed something | Stop, then `pip install -U ytmusicapi` |
| `Can't reach YouTube Music: ...` | No connection, or YouTube Music refuses | Check your connection, try later |
| `YouTube Music answered none of the searches` | Every search failed. Your earlier files stay as they were | Try later, update ytmusicapi |
| `The login in headers_auth.json doesn't work` | The optional login is too old. The search continues without it | Delete the file or make a new one, see [Setup](setup.md) |

## Spotify

| Message | Meaning | What to do |
|---|---|---|
| `Spotify no longer accepts the saved login` | You have to log in again | Log in in the browser that opens |
| `Spotify authentication failed: ...` | Often the settings in `.env` | See [Setup](setup.md) |
| `SPOTIPY_REDIRECT_URI has to be an address on this computer with a port` | The address in `.env` can't be used | Use one like `http://127.0.0.1:8888/callback` |
| `Access denied to liked songs` | The login lacks the permission | [Log in again](#log-in-again) |
| `Playlist not found: ...` | No playlist fits the name, or the ID doesn't exist | `spotyt list` shows names and numbers |
| `Several playlists fit ...` | The part of the name isn't enough | Use the number or URL from the message |
| `Access denied to playlist: ... (may be private)` | Your account can't read it | Check which account you are logged in with |
| `Spotify rate limit hit: retry-after=...s` | Too many requests | Wait that long, then run again |
| `Spotify sent 98 of 100 songs` | The list was incomplete, also if it was read again | Export again later with `--fresh` |

### Log in again

Delete the saved login. The next command that needs it opens the browser:

```bash
rm ~/.spotyt/spotify.json     # Spotify
rm ~/.spotyt/youtube.json     # YouTube, only used to create playlists
```

## Creating YouTube playlists

| Message | Meaning | What to do |
|---|---|---|
| `Missing YouTube settings in .env: ...` | `push` needs its own login | See [Setup](setup.md) |
| `Stopped: 40 videos were not added. The quota resets at midnight Pacific Time` | YouTube accepts no more today | See below |
| `YouTube playlist creation failed: daily quota reached` | The same, before the playlist was made | Try again tomorrow |
| `Skipping video ... due to API error` | YouTube refused this video. The others are still added | Add it by hand, if it works on YouTube |
| `Not in the playlist, because no video was found: 5` | These songs have no video | See [Songs that are missing](#songs-that-are-missing) |

`push` can't continue a playlist that is only partly filled. Running it again makes a second one.

## Files and runs

| Message | Meaning | What to do |
|---|---|---|
| `Another run is using ... Wait until it has finished` | Two runs want the same files | Wait, or stop the other one |
| `Another run changed ... Load it again to continue` | The file was changed after it was opened | Run the command again |
| `This drive has no file locks` | `spotyt` can't notice a second run there | Don't start two runs at once |
| `Song 12 in ... can't be used: ...` | The JSON was damaged, often while editing it | Correct the song, or start again with `--fresh` |
| `... was not exported yet` | There is no earlier run with this name in this folder | Use the same name and the same `-o` folder as before |
| `No videos in ... yet: run the search first` | Only the export was done | `spotyt search`, or `spotyt run` |
| `... has songs that were made with other options` | Your options differ from last time | See [Options](options.md) |

Stopping with Ctrl+C also ends yt-dlp. If `spotyt` was killed, a yt-dlp that was running can still finish its file. That file isn't used,
and the next run removes it.

## Lyrics, sound and covers

| Message | Meaning | What to do |
|---|---|---|
| `LRCLIB didn't answer for 7 songs, so they have no lyrics yet` | The songs are fine, only the lyrics are missing | `spotyt lyrics "My Playlist"` later |
| `LRCLIB says we ask too fast` | It waits and then asks more slowly | Nothing |
| `... has no volume tags: ...` | The volume couldn't be measured | `spotyt sound "My Playlist"` |
| `SponsorBlock doesn't answer, so parts without music are still in it` | The song is complete, with the talking | `spotyt sound "My Playlist" --sponsorblock` later |
| `Artwork embedding failed: No cover found` | Neither Spotify nor YouTube sent one | Run the same command again, it tries once more |

More about these in [Tags and sound](tags-and-sound.md).

## Logs

Everything on the screen is also added to `logs/spotyt.log`, in the folder where you start the command. The `-o` folder doesn't change that.

```bash
spotyt run "My Playlist" --debug     # every detail, on the screen and in the log
spotyt run "My Playlist" --quiet     # only warnings and errors on the screen, the log has the rest
tail -f logs/spotyt.log              # follow a run from another window
```

Without `--debug`, the details are not saved, so use it to find a problem. It includes everything that yt-dlp says.
With one song at a time the log is easier to read:

```bash
spotyt run "My Playlist" --debug -t 0
```

The log only grows. You can delete it when no run is active. It has the names of your songs and folders, so read it before you share it.
