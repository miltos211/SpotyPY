# Setup

How to install spotyt, connect it to Spotify and, if you want to create YouTube playlists, to YouTube.

1. Install Python, Node.js and ffmpeg
2. Install spotyt
3. Connect Spotify
4. Optional: connect YouTube, only needed for `spotyt push`

## 1. Programs you need

| Program | Version | Used for |
|---|---|---|
| Python | 3.11 or newer | spotyt itself |
| Node.js | 22 or newer | yt-dlp needs it to download from YouTube |
| ffmpeg | a recent one, with MP3 support | Making MP3s, checking songs, changing the sound, converting covers |

yt-dlp is needed too, but it is installed together with spotyt in step 2.

macOS, with [Homebrew](https://brew.sh):

```bash
brew install python node ffmpeg
```

Linux (Debian and Ubuntu; other systems have similar packages):

```bash
sudo apt install python3 python3-venv ffmpeg
```

Get Node.js from [nodejs.org](https://nodejs.org) if the package of your system is older than version 22.

Check what you have:

```bash
python3 --version
node --version
ffmpeg -version
```

Exporting and searching also work without Node.js and ffmpeg. Downloading stops at the first song with a
message that says what is missing.

## 2. Install spotyt

```bash
git clone https://github.com/miltos211/SpotyPY.git
cd SpotyPY
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

This installs the `spotyt` command and all Python packages. Run `source .venv/bin/activate` again in every new terminal, or start it with
its full path, `.venv/bin/spotyt`.

Check it:

```bash
spotyt --help
```

YouTube changes often. If downloads stop working, update yt-dlp first:

```bash
pip install -U "yt-dlp[default]"
```

## 3. Connect Spotify

You need your own Spotify app. It only gives you the keys for the login.

1. Open the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and create an app. If it asks which API you use,
   choose the Web API
2. Add this redirect URI to the app: `http://127.0.0.1:8888/callback`
3. Copy the client ID and the client secret
4. Create a file called `.env` in the project folder:

```
SPOTIPY_CLIENT_ID=your_client_id
SPOTIPY_CLIENT_SECRET=your_client_secret
SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback
```

5. Make it readable only by you:

```bash
chmod 600 .env
```

The names start with `SPOTIPY`, with a P: that is the Python package for Spotify.

The redirect URI has to be exactly the same in `.env` and in the Spotify app. It has to start with `http://127.0.0.1:` and a port, so that
spotyt can receive the answer of the browser. Another port is fine if 8888 is in use.

### The first login

Run a command that needs Spotify, for example:

```bash
spotyt list
```

Your browser opens. Log in and allow the access. The browser then goes to the redirect URI, where spotyt is waiting, and the command
continues in the terminal. The login is saved, so later commands don't ask again.

The browser has to run on the same computer as spotyt. The access is for reading only: spotyt can't change anything in your Spotify account.

## 4. Connect YouTube (optional)

Searching and downloading need no YouTube login. Only `spotyt push`, which creates the playlist on YouTube, does.

1. Create a project in the [Google Cloud Console](https://console.cloud.google.com)
2. Enable the YouTube Data API v3
3. Create an OAuth client ID of the type "Desktop app"
4. Add these lines to `.env`:

```
YT_CLIENT_ID=your_client_id
YT_CLIENT_SECRET=your_client_secret
YT_REDIRECT_URI=http://localhost
```

All three have to be there, otherwise the login stops and names the missing ones. The value of `YT_REDIRECT_URI` is not used for the login:
spotyt waits on `http://localhost` with a free port that changes every time. This is why the client has to be a desktop app.

At the first `spotyt push` the browser opens. Log in with the Google account that should own the playlist and allow the access. This login is
saved too. It can manage the YouTube account, not only read it.

### YouTube Music headers (optional)

The search uses YouTube Music without a login. If you want it to use your account, save the headers of your browser:

```bash
ytmusicapi browser --file headers_auth.json
```

The command explains what to copy. spotyt looks for `headers_auth.json` in the folder where you run it. If the file doesn't work, for example
because it is too old, spotyt shows a warning and searches without it. Keep this file private, it gives access to your account.

## Where the settings are read from

spotyt looks for `.env` in the current folder and the folders above it, then in the project folder. A value that is already set in your
terminal wins over both files, and the first file wins over the second.

## Saved logins

They are in `.spotyt` in your home folder, readable only by you:

| File | What it is |
|---|---|
| `~/.spotyt/spotify.json` | Spotify login |
| `~/.spotyt/youtube.json` | YouTube login |
| `~/.spotyt/presets.json` | Your own presets, no login. See [Options](options.md) |

To log out, or to use another account, delete the file of that login. The browser opens again the next time it is needed. If Spotify or
Google no longer accepts a saved login, the browser opens by itself.

If you used an early version: its Spotify login (`.cache` in the project folder) is copied to the new place once. For YouTube you log in
again, and the old `token.pickle` can be deleted.

## Folders

spotyt creates its folders where you run it:

```
out/        the songs of each playlist as JSON, with their videos and what was downloaded
songs/      the MP3s, with a folder for each playlist
unedited/   only if the sound of MP3s was changed: the MP3s as they were before
logs/       spotyt.log
```

To keep the music somewhere else, give a folder with `-o`:

```bash
spotyt run "My Playlist" -o ~/Music/spotyt
```

`out/`, `songs/` and `unedited/` are then created there. `logs/` always stays in the current folder. Use the same `-o` every time, otherwise
spotyt doesn't find the earlier run.

## Next

- [Usage](usage.md): get your first playlist
- [Troubleshooting](troubleshooting.md): if something doesn't work
