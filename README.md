# SpotifyToYT

Downloads your Spotify playlists and liked songs as MP3s, with tags, covers and lyrics. The songs come from YouTube, and `spotyt` can also
create the same playlist there. It is a command, a menu and a Python library.

It runs on macOS and Linux. Windows isn't tested.

## Install

You need Python 3.11 or newer, Node.js 22 or newer, and ffmpeg.

```bash
git clone https://github.com/miltos211/SpotyPY.git
cd SpotyPY
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Then create a Spotify app and put its keys into a file called `.env`. [Setup](docs/setup.md) shows how, step by step.

## Use

```bash
spotyt                               # a menu that asks what to do
spotyt list                          # your playlists
spotyt run "My Playlist"             # get all songs, or continue an earlier run
spotyt run --liked-songs             # the same for your liked songs
spotyt sync "My Playlist"            # later: get the songs you added on Spotify
spotyt push "My Playlist"            # create the playlist on YouTube
```

The MP3s are in `songs/My_Playlist/`. You can stop at any time with Ctrl+C. During the downloads, the same command continues where it stopped.

Long playlists take a while: about 240 songs an hour at most. The waiting is on purpose, so that YouTube doesn't block you.

From Python:

```python
from spotyt import Pipeline

playlist, counts = Pipeline().run("My Playlist")
print(counts["success"], "new songs in", playlist.songs_folder)
```

## Documentation

- [Setup](docs/setup.md): install it, connect Spotify and YouTube
- [Usage](docs/usage.md): all commands for getting songs, and the menu
- [Your library](docs/library.md): check and change songs you already have
- [Tags, covers, lyrics and sound](docs/tags-and-sound.md): what is in the MP3s, and what they are called
- [Options](docs/options.md): every option, and presets for certain players
- [Python](docs/python.md): use it as a library
- [Troubleshooting](docs/troubleshooting.md): what the messages mean and what to do
- [How it works](docs/how-it-works.md): for developers

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [tests/README.md](tests/README.md). MIT license, see [LICENSE](LICENSE).
