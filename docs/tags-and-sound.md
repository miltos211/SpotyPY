# Tags, covers, lyrics and sound

What `spotyt` writes into your MP3s, what it can change in their sound, and what the files are called.
New songs get all of this from `spotyt run`, `sync` and `download`. For songs you already have, there is a command for each part:

| Part | Command for songs you have | Changes the music |
| --- | --- | --- |
| [Tags](#tags) | `spotyt update` | No |
| [Covers](#covers) | `spotyt covers` | No |
| [Lyrics](#lyrics) | `spotyt lyrics` | No |
| [Volume, silence and talking](#volume-silence-and-talking) | `spotyt sound` | Only with `--volume file`, `--trim-silence` or `--sponsorblock` |
| [Names and folders](#names-and-folders) | `spotyt rename` | No |

All of them take a playlist or `--liked-songs`. More about these commands is in [Songs you already have](library.md).
Every option with its default is in [Options](options.md), and `spotyt options` shows them too.

## Tags

The tags come from Spotify. With the usual options:

- All artists are written, also guests
- `The Killers` are sorted under K
- "2011 Remaster", "Radio Edit" and the like move from the title to the subtitle. Remixes, live and acoustic versions keep their title
- If your playlist has the same recording from several albums, it gets the earliest year of them
- If it has a song from several albums but only one MP3 of it, that one gets the original album, with its year and cover

Each of these can be changed or turned off:

```bash
spotyt run "My Playlist" --no-clean-titles --artists first --sort-names the,los,die
spotyt update "My Playlist" --artists first --preview     # songs you have: only show what would change
```

### What is written

Tags are saved as ID3v2.3. Tags without a value are left out. Which ones are shown or used depends on your player. New downloads lose all other tags, such as those from yt-dlp.

| ID3 frame | Meaning | Option |
| --- | --- | --- |
| `TIT2` | Title | `--clean-titles` |
| `TIT3` | Subtitle, such as "2011 Remaster" | `--clean-titles` |
| `TXXX:VERSION` | Remix, Live, Acoustic, Instrumental or Demo, if the title says so | `--version-labels` |
| `TPE1` | Artists, with `; ` between them | `--artists`, `--artist-separator` |
| `TXXX:ARTISTS` | Each artist as a separate value. Always all of them | `--separate-artists` |
| `TPE2` | Artist of the album. With `song`: everyone on the song, if there are several | `--album-artist`, `--artist-separator` |
| `TSOP`, `TSO2` | Artist and album artist for sorting, such as "Killers, The" | `--sort-names` |
| `TALB` | Album | `--original-album` |
| `TYER` | Year | `--earliest-year`, `--original-album` |
| `TRCK`, `TPOS` | Number of the song and of the disc, with totals such as 7/10 | `--totals` (only the totals) |
| `TCMP` | Marks albums by various artists as compilations | `--compilation` |
| `TXXX:MusicBrainz Album Type` | album, single or compilation | `--release-type` |
| `TCON` | Genre. Spotify only has genres for artists, so it is the one of the artist | `--genres` (how many, 0 for none) |
| `TXXX:ITUNESADVISORY` | 1 if the song is explicit, otherwise 0 | |
| `TSRC` | ISRC, the code of the recording | |
| `TLEN` | Length on Spotify, in milliseconds | |
| `WOAR` | Address of the song on Spotify | |
| `TXXX:SPOTYT_ID` | Instead of `WOAR`, for songs without an address, such as your own files on Spotify | |
| `TXXX:SPOTYT_ADDED` | Date you added the song on Spotify. Off by default | `--date-added` |
| `APIC` | Cover | See [Covers](#covers) |
| `USLT` | Lyrics, also timed ones | `--lyrics`, `--lyrics-place` |
| `TXXX:REPLAYGAIN_TRACK_GAIN`, `..._TRACK_PEAK`, `..._REFERENCE_LOUDNESS` | How loud the song is (ReplayGain) | `--volume tags`, `--loudness`, `--max-peak` |
| `COMM:iTunNORM` | The same for Sound Check in Apple Music | As above |

`spotyt` also leaves notes for itself: `SPOTYT_LYRICS`, `SPOTYT_VOLUME`, `SPOTYT_SOUND` and `SPOTYT_REPLACEMENT` (all `TXXX`).
Don't remove these, or `WOAR`, `TSRC` and `SPOTYT_ID`: they tell which song it is, which lyrics and volume tags are from `spotyt`,
and what was changed in the sound.

Genres and totals are only known if the playlist was exported with `--details`, which is the default.
`spotyt details "My Playlist"` adds them to a playlist that lacks them.

## Covers

The first cover that works is used, in this order:

1. The album cover from Spotify: the original (often 1000 to 2000 pixels wide), then 640, then 300 pixels
2. The picture from YouTube: 640, then 300 pixels. Normal videos only have a few fixed sizes, up to 1280 pixels, and the biggest is taken

No extra login is needed for them. If there is no cover at all, the song is kept without one and the next run tries again.

```bash
spotyt covers "My Playlist"                                    # bigger covers for songs you have
spotyt run "My Playlist" --cover-sources spotify               # never pictures from YouTube
spotyt run "My Playlist" --youtube-cover-sizes original,640    # originals from YouTube too
```

Not every player shows every image. Other formats than JPG, colors for printing (CMYK), grayscale and progressive covers
are turned into normal JPGs. You can also set limits:

```bash
spotyt covers "My Playlist" --cover-max-kb 1300 --cover-max-width 1500
```

- Converted covers lose a little quality. `--cover-quality` sets how much, from 1 (best) to 31
- `--no-cover-jpg` keeps their format, unless they are over one of your limits
- If ffmpeg can't convert a cover, it stays as it is

## Lyrics

Lyrics come from [lrclib.net](https://lrclib.net), a free site without a login. It is asked for the title, first artist, album and length.
If it doesn't know that release, the title and artist are searched, and only songs with about the same length are used.

You get timed lyrics, which players can show line by line, or plain ones if there are no timed ones.

```bash
spotyt lyrics "My Playlist"                      # songs you have
spotyt lyrics "My Playlist" --lyrics plain       # or timed, best (the default), off
spotyt lyrics "My Playlist" --lyrics-place both  # in the MP3 and in a file next to it
spotyt run "My Playlist" --lyrics off            # new songs without lyrics
```

- `--lyrics-place` is `mp3` (the default), `file` or `both`. Files are called like the MP3, with `.lrc` for timed lyrics and `.txt` for plain ones.
  If lyrics are in the MP3 already, `file` adds the file and leaves them there too
- Lyrics from you or another program are never replaced or removed. `--lyrics off` with `spotyt lyrics` removes only those from `spotyt`
- If the MP3 is more than 5 seconds longer or shorter than the song on Spotify, the times would be wrong, so it gets no timed lyrics.
  `--lyrics-length-difference` changes that
- There are 2 seconds between two questions, because the site refuses who asks too fast. 1000 songs take at least 35 minutes or so.
  During downloads you hardly notice it
- If the site doesn't answer during a download, the song has no lyrics yet. `spotyt lyrics` gets them later
- Songs without lyrics are remembered. `--again` asks for them again

## Volume, silence and talking

This needs ffmpeg, like the downloads.

```bash
spotyt sound "My Playlist" --preview         # measure songs you have, change nothing
spotyt sound "My Playlist"                   # write volume tags
spotyt sound "My Playlist" --volume file     # change the volume in the MP3s
spotyt sound "My Playlist" --trim-silence    # shorten long silence at the end
spotyt sound "My Playlist" --sponsorblock    # cut talking out of normal videos
spotyt sound "My Playlist" --volume off      # no volume tags, and the unedited sound
```

Each command sets all sound options, not only the one you write. To have the volume changed and the silence removed, write both:
`--volume file --trim-silence`. If your songs were made with other options, you are asked first.

### Volume

Songs from different albums are not equally loud. `--volume` has three values:

| Value | What it does | Where it works |
| --- | --- | --- |
| `tags` (the default) | Writes how loud a song is into its tags. The sound stays as it is | In players that use ReplayGain or Sound Check |
| `file` | Changes the volume in the MP3 | Everywhere, because it is in the sound itself |
| `off` | Nothing | |

- The volume changes by the same amount for the whole song, so its quiet and loud parts keep their difference
- The goal is -14 LUFS (`--loudness`). Songs are made louder only until their loudest moment reaches -1 dB (`--max-peak`),
  so some quiet ones stay a bit quieter than the others
- With `file`, differences under 0.5 dB are left as they are
- Volume tags from other programs are never replaced or removed. `spotyt sound` leaves such songs alone, unless you use `--volume off`

### Silence at the end

`--trim-silence` shortens silence of more than 3 seconds at the end of a song. 1 second of it stays. Off by default.
`--silence-over`, `--silence-kept` and `--silence-level` change these values.

### Talking in videos

If YouTube has no official version of a song, you get it from a normal video or a lyrics video. Those can have talking or other parts
without music. `--sponsorblock` cuts them out. Off by default.

- The users of [SponsorBlock](https://sponsor.ajay.app) mark these parts, so not every video has them
- Official songs are never looked up or cut
- SponsorBlock only gets the start of a code made from the video's ID, not the ID
- Nothing is cut if the song would get more than 5 seconds shorter than on Spotify, or if the video's length has changed since it was marked
- Songs are not looked up again as long as the sound options stay the same. To look again, use `--no-sponsorblock`, then `--sponsorblock`
- If SponsorBlock doesn't answer during a download, the song is kept uncut, and `spotyt sound --sponsorblock` tries again
- After a cut the length may fit for timed lyrics. `spotyt lyrics "My Playlist" --lyrics timed` looks for them

### What costs quality

YouTube has no MP3s, so every new song is converted once. That can't be avoided. Beyond that:

| Option | New songs | Songs you have |
| --- | --- | --- |
| `--volume tags` | No loss | No loss |
| `--volume file` | No extra loss, it is done in the same conversion | Converted again, a little loss |
| `--trim-silence` | The same | The same, if there is something to remove |
| `--sponsorblock` | The same | The same, if there is something to cut |

Songs that need no change are not converted again. Changing the values later doesn't add up, because `spotyt` starts from the unedited MP3 each time.
That needs the unedited copies.

`spotyt sound` converts with `--quality 0`, the best. If you downloaded with another quality, you are asked first. To keep yours, write it here as well.

### Unedited copies

If the sound of a song is changed, the MP3 without the changes is kept in `unedited/`, next to `songs/`, in the same folders and with the same name.

- To go back, use `spotyt sound "My Playlist" --volume off`. For volume tags instead, leave out `--volume off`.
  The songs get their unedited sound and keep their current tags, cover and lyrics. The copies are removed, because they are no longer needed
- Use this command instead of copying files from `unedited/` yourself: the copies can lack the cover and lyrics
- They need up to as much space as the songs themselves
- `--no-keep-unedited` doesn't keep them. Then there is no way back
- If a copy is gone, `spotyt` leaves that song alone instead of converting the changed MP3 once more

## Names and folders

All songs of a playlist are in one folder and are called like their title. If two songs have the same title, the later one gets the artist added.
`--file-names` changes that:

```bash
spotyt run "My Playlist" --file-names "{artist} - {title}"               # new songs
spotyt rename "My Playlist" --file-names "{artist}/{title}" --preview    # songs you have: only show the new names
spotyt rename "My Playlist" --file-names "{artist}/{title}"              # a folder for each artist
spotyt rename "My Playlist"                                              # back to one folder
```

Put the pattern in quotes. A `/` makes a folder.

| Field | What it is |
| --- | --- |
| `{title}` | The title as on Spotify. Has to be in the name of the file, not only in a folder |
| `{artist}`, `{artists}` | The first artist, or all of them |
| `{albumartist}`, `{album}` | The artist of the album, and the album as `spotyt` wrote it into the tags |
| `{year}` | Of that album, also if the year in the tags is an earlier one |
| `{track}` | `07`, or `2-07` if the album has several discs |
| `{genre}` | The first one |

For a folder per album, meant for Jellyfin and similar servers: `"{albumartist}/{album} ({year})/{track} {title}"`.
The preset `jellyfin` has this pattern, see [Options](options.md).

- If the year, track or genre isn't known, it is left out together with its brackets
- Characters that files can't have, such as `?`, are left out, and long names are shortened
- Lyrics files and the copies in `unedited/` move along
- No file is ever replaced. If a name is taken, the song gets the artist or a number added
- Songs are found again after `spotyt rename`, so nothing is downloaded twice. With another pattern in `spotyt run`, songs you have keep their names

## From Python

Each part has its own settings class, with the same options:

```python
from spotyt import CoverFinder, Files, Lyrics, Pipeline, Sound, Tags

pipeline = Pipeline(tags=Tags(clean_titles=False, sort_names=("the", "los", "die")), covers=CoverFinder(sizes=(640, 300), sources=("spotify",)),
                    lyrics=Lyrics(lyrics="timed"), sound=Sound(volume="file"), files=Files(names="{artist}/{title}"))
playlist = pipeline.load("My Playlist")
pipeline.update(playlist)
pipeline.update_covers(playlist)
pipeline.add_lyrics(playlist)
pipeline.adjust_sound(playlist)
pipeline.rename(playlist)
```

`CoverFinder().find(song)` returns the cover of one song of `playlist.songs`, or `None`. More is in [Python](python.md).
