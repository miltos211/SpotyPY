"""The menu of the spotyt command: asks what to do, then lets Pipeline do it. Can be removed without affecting the rest."""
from functools import partial

from spotyt.cli.common import ask_choice, describe_error, show_downloads, show_playlists, show_push
from spotyt.cli.options import ask_about_options
from spotyt.config import MAX_THREADS
from spotyt.errors import SpotytError
from spotyt.log import get_logger

logger = get_logger("spotyt")

LIKED_SONGS = object()

MAIN_MENU = """
=== SpotifyToYT ===
1. Run everything (export, search, download)
2. Continue an earlier run
3. Show my playlists
4. One step only
5. Create a YouTube playlist
6. Get songs that are new on Spotify
0. Exit
Choose: """

STEP_MENU = """
=== One step only ===
1. Export a playlist from Spotify
2. Search the videos of an exported playlist
3. Download the songs of a searched playlist
0. Back
Choose: """

PRIVACY_MENU = """
1. private
2. unlisted
3. public
Who can see it (Enter for private): """

def run_menu(pipeline):
    """Returns when the user chooses Exit. A step that fails leads back to the menu"""
    pipeline.on_other_options = partial(ask_about_options, preset=pipeline.preset)
    actions = {"1": run_everything, "2": continue_run, "3": show_my_playlists, "4": run_one_step, "5": create_youtube_playlist,
               "6": get_new_songs}
    while True:
        try:
            choice = ask_choice(MAIN_MENU, [*actions, "0"])
            if choice == "0":
                return
            actions[choice](pipeline)
        except EOFError:  # nobody there to answer
            return
        except SpotytError as e:
            logger.error(describe_error(e))

# Questions

def ask_yes(question, default):
    return ask_choice(f"{question} ({'Y/n' if default == 'y' else 'y/N'}): ", ["y", "yes", "n", "no"], default) in ("y", "yes")

def ask_number(question, lowest, highest=None, default=None):
    """Enter gives the default"""
    while True:
        answer = input(question).strip()
        if not answer:
            return default
        if answer.isdecimal() and lowest <= int(answer) and (highest is None or int(answer) <= highest):
            return int(answer)
        logger.warning(f"Please enter a number from {lowest}" + ("" if highest is None else f" to {highest}"))

def ask_threads(pipeline):
    pipeline.threads = ask_number(f"Songs at the same time, 0-{MAX_THREADS} (Enter for {pipeline.threads}): ",
                                  0, MAX_THREADS, default=pipeline.threads)

def ask_limit():
    return ask_number("How many of the newest songs (Enter for all): ", 1)

def ask_playlist():
    """Returns what the user typed, or LIKED_SONGS"""
    while True:
        answer = input("Playlist name, number, URL or ID (L for your liked songs): ").strip()
        if answer:
            return LIKED_SONGS if answer.lower() == "l" else answer

def ask_file(pipeline, searched):
    """Lets the user choose an earlier run, or any other file. Returns a Playlist"""
    files = pipeline.earlier_files(searched)
    lines = [f"{number}. {file.stem.removesuffix('-enriched')}" for number, file in enumerate(files, 1)]
    choices = [str(number) for number in range(1, len(files) + 1)]
    choice = ask_choice("\n".join(["", *lines, "F. Another file", "Choose: "]), [*choices, "f"])
    if choice != "f":
        return pipeline.open_file(files[int(choice) - 1])
    path = input("JSON file: ").strip()
    if not path:
        raise SpotytError("No file chosen")
    return pipeline.open_file(path)

def ask_songs_folder(playlist, pipeline):
    """Only for files outside out/: their songs can be anywhere"""
    if playlist.enriched_file.parent in {file.parent for file in pipeline.earlier_files()}:
        return playlist
    folder = input(f"Folder for the songs (Enter for {playlist.songs_folder}): ").strip()
    return pipeline.open_file(playlist.enriched_file, folder) if folder else playlist

# What the menu can do

def run_everything(pipeline):
    choice = ask_playlist()
    liked = choice is LIKED_SONGS
    earlier = pipeline.earlier_liked_songs() if liked else pipeline.earlier_run(choice)
    fresh = not (earlier and ask_yes(f"Found an earlier run of {earlier.name} with {len(earlier.songs)} songs. Continuing won't pick up "
                                     "songs added to Spotify since then. Continue it?", "y"))
    limit = ask_limit() if liked and fresh else None
    ask_threads(pipeline)
    playlist, counts = pipeline.run_liked_songs(limit, fresh=fresh) if liked else pipeline.run(choice, fresh=fresh)
    finish(pipeline, playlist, counts)

def get_new_songs(pipeline):
    choice = ask_playlist()
    ask_threads(pipeline)
    show_downloads(*(pipeline.sync_liked_songs() if choice is LIKED_SONGS else pipeline.sync(choice)))

def continue_run(pipeline):
    playlist = ask_songs_folder(ask_file(pipeline, searched=True), pipeline)
    ask_threads(pipeline)
    finish(pipeline, playlist, pipeline.download(playlist))

def finish(pipeline, playlist, counts):
    if show_downloads(playlist, counts) and ask_yes("Create a YouTube playlist?", "n"):
        push(pipeline, playlist)

def show_my_playlists(pipeline):
    show_playlists(pipeline.playlists())

def run_one_step(pipeline):
    choice = ask_choice(STEP_MENU, ["1", "2", "3", "0"])
    if choice == "1":
        playlist = ask_playlist()
        if playlist is LIKED_SONGS:
            pipeline.export_liked_songs(ask_limit())
        else:
            pipeline.export(playlist)
    elif choice == "2":
        playlist = ask_file(pipeline, searched=False)
        ask_threads(pipeline)
        pipeline.search(playlist)
    elif choice == "3":
        playlist = ask_songs_folder(ask_file(pipeline, searched=True), pipeline)
        ask_threads(pipeline)
        show_downloads(playlist, pipeline.download(playlist))

def create_youtube_playlist(pipeline):
    push(pipeline, ask_file(pipeline, searched=True))

def push(pipeline, playlist):
    title = input(f"Title (Enter for {playlist.name}): ").strip()
    options = {"1": "private", "2": "unlisted", "3": "public"}
    privacy = options[ask_choice(PRIVACY_MENU, list(options), "1")]
    show_push(pipeline.push(playlist, privacy, title=title or None))
