"""The spotyt command: every step of Pipeline from the command line. Without arguments it opens the menu."""
import argparse
import os
import shlex
import sys

from spotyt.cli.common import (describe_error, show_check, show_checked_song, show_cover, show_covers, show_details, show_downloads,
                               show_lyrics, show_new_songs, show_playlists, show_push, show_song_lyrics)
from spotyt.cli.menu import run_menu
from spotyt.cli.options import (add_answers, add_options, add_presets, check_options, show_options, show_presets, show_unusual_options,
                                use_preset)
from spotyt.cli.sound import run_sound
from spotyt.cli.update import run_rename, run_update
from spotyt.config import DEFAULT_THREADS, MAX_THREADS
from spotyt.log import get_logger, setup_logging
from spotyt.pipeline import Pipeline

logger = get_logger("spotyt")

EXAMPLES = """
Examples:
  spotyt                               # Menu that asks what to do
  spotyt list                          # Your playlists, with their numbers
  spotyt run "My Playlist"             # Export, search and download. Continues an earlier run
  spotyt run 12 --fresh                # Playlist number 12, with songs added since the last run
  spotyt sync "My Playlist"            # Get the songs added on Spotify since the last run
  spotyt run --liked-songs --limit 5   # Your 5 newest liked songs
  spotyt push "My Playlist"            # Create the playlist on YouTube
  spotyt status "My Playlist"          # What its files are called, and if there is an earlier run
  spotyt check "My Playlist"           # Look for broken songs, and for songs with the wrong length
  spotyt update "My Playlist" --preview  # What today's tags would change in songs you already have
  spotyt run "My Playlist" --preset jellyfin   # Several options at once, for a certain player
  spotyt presets                       # Which ones there are, and how to make your own
  spotyt options                       # Everything you can change, with explanations

One step at a time: export, search, download, push.
Files go to out/ and songs/ in the current folder, or in the folder given with -o.
"""

def add_playlist(parser, liked_songs=False, limit=False):
    parser.add_argument("playlist", nargs="?" if liked_songs else None,
                        help="Name (or a part of it), number from the list, URL or ID. Use the same one for every step")
    if liked_songs:
        parser.add_argument("--liked-songs", action="store_true", help="Your liked songs instead of a playlist")
    if limit:
        parser.add_argument("--limit", type=positive, help="Only the newest liked songs")

def positive(text):
    if int(text) < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return int(text)

def options_parser(group):
    return parser_with(add_options, group)

def parser_with(add, *values):
    """To be used as a part of several commands"""
    parser = argparse.ArgumentParser(add_help=False)
    add(parser, *values)
    return parser

def add_update_kinds(update):
    kind = update.add_mutually_exclusive_group()
    kind.add_argument("--preview", action="store_true", help="Only show what would change")
    kind.add_argument("--undo", action="store_true", help="Take back the last update. Again: the one before")

def add_again(command):
    add_playlist(command, liked_songs=True)
    command.add_argument("--again", action="store_true", help="Also ask for songs that had no lyrics last time")

def add_sound(command):
    add_playlist(command, liked_songs=True)
    add_options(command, "download", only=["quality"])
    command.add_argument("--preview", action="store_true", help="Only measure the songs and show what would change")

def add_rename(command):
    add_playlist(command, liked_songs=True)
    command.add_argument("--preview", action="store_true", help="Only show the new names")

def add_delete(command):
    command.add_argument("--delete", metavar="NAME", help="Delete one of your own first")

def build_parser():
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("-q", "--quiet", action="store_true", help="Only show warnings and errors")
    shared.add_argument("--debug", action="store_true", help="Show and save detailed messages")
    shared.add_argument("-o", "--output-dir", default=".", help="Folder for out/ and songs/ (default: the current folder)")
    threads = argparse.ArgumentParser(add_help=False)
    threads.add_argument("-t", "--threads", type=int, choices=range(MAX_THREADS + 1), default=DEFAULT_THREADS, metavar="N",
                         help=f"Songs handled at the same time, 0-{MAX_THREADS}. 0 means one by one (default: {DEFAULT_THREADS})")
    exporting, searching, downloading, tagging, covers, lyrics, sound, names = map(
        options_parser, ("export", "search", "download", "tags", "covers", "lyrics", "sound", "files"))
    answers, presets = parser_with(add_answers), parser_with(add_presets)
    everything = [threads, presets, searching, downloading, tagging, covers, lyrics, sound, names]

    parser = argparse.ArgumentParser(prog="spotyt", description="Move Spotify playlists to YouTube", epilog=EXAMPLES,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, action, text, *parents):
        command = commands.add_parser(name, help=text, description=text, parents=[shared, *parents])
        command.set_defaults(action=action)
        return command

    add("menu", open_menu, "Ask what to do. Also opens without a command", exporting, *everything)
    add("list", list_playlists, "Show your playlists")
    add_playlist(add("export", export_songs, "Save the songs of a playlist", exporting, presets), liked_songs=True, limit=True)
    search = add("search", find_videos, "Find the YouTube videos of an exported playlist", threads, searching, presets, answers)
    add_playlist(search, liked_songs=True)
    search.add_argument("--missing", action="store_true", help="Only songs without a video. Everything else stays as it is")
    add_playlist(add("download", download_songs, "Download the songs of a searched playlist", *everything, answers))
    add_playlist(add("covers", improve_covers, "Give downloaded songs a bigger cover, if there is one, and convert covers that players can't show", covers, presets),
                 liked_songs=True)
    add_again(add("lyrics", add_words, "Give downloaded songs lyrics from lrclib.net. Lyrics that are there stay", lyrics, presets))
    add_sound(add("sound", change_sound, "Make downloaded songs equally loud, or remove silence at their end", threads, sound, presets, answers))
    add_rename(add("rename", rename_files, "Give downloaded songs other names or folders. Lyrics files and unedited MP3s move with them", names, presets, answers))
    details = add("details", complete_details, "Add album artists, genres, totals and so on to a playlist that was exported by an earlier version")
    add_playlist(details, liked_songs=True)
    add_options(details, "export", only=["export-tries", "details-pause"])
    update = add("update", update_songs, "Give downloaded songs the tags that new ones get. The music stays as it is", threads, tagging, presets, answers)
    add_playlist(update, liked_songs=True)
    add_update_kinds(update)
    check = add("check", check_files, "Look for broken songs, and for songs with the wrong length. Only looks, changes nothing", threads)
    add_playlist(check, liked_songs=True)
    add_options(check, "search", only=["max-length-difference"])
    push = add("push", push_playlist, "Create the playlist on YouTube")
    add_playlist(push)
    push.add_argument("-p", "--privacy", choices=["private", "unlisted", "public"], default="private", help="default: private")
    push.add_argument("--title", help="Default: the name of the files")
    run = add("run", run_steps, "Export, search and download. Continues an earlier run", exporting, *everything, answers)
    add_playlist(run, liked_songs=True, limit=True)
    run.add_argument("--fresh", action="store_true", help="Export and search again. Songs already downloaded are kept")
    sync = add("sync", sync_songs, "Get the songs that were added on Spotify since an earlier run. Keeps everything that is there",
               exporting, *everything, answers)
    add_playlist(sync, liked_songs=True)
    sync.add_argument("--preview", action="store_true", help="Only list the new songs")
    add_playlist(add("status", show_status, "Show the name of the files, and if there is an earlier run"), liked_songs=True)
    add_delete(add("presets", explain_presets, "Show the presets: several options under one name, for a certain player", exporting, *everything))
    explain = add("options", explain_options, "Explain everything you can change, and show what a playlist was made with")
    explain.add_argument("playlist", nargs="?", help="Like in the other commands")
    explain.add_argument("--liked-songs", action="store_true", help="Your liked songs instead of a playlist")
    return parser

def check_choice(parser, args):
    """Either a playlist or the liked songs"""
    if "liked_songs" not in args or args.command == "options":
        return
    if bool(args.playlist) == args.liked_songs:
        parser.error("choose either a playlist or --liked-songs")
    if getattr(args, "limit", None) and not args.liked_songs:
        parser.error("--limit only works with --liked-songs")
    if args.command == "search" and args.liked_songs and not args.missing:
        parser.error("--liked-songs only works with --missing here. To search all of them again: spotyt run --liked-songs --fresh")

def _earlier_songs(pipeline, args):
    """The chosen playlist. Returns None if there is none"""
    playlist = pipeline.earlier_liked_songs() if args.liked_songs else pipeline.load(args.playlist)
    if not playlist:
        logger.error("No earlier run of your liked songs in this folder")
    return playlist

# What each command does. Returns False if it failed

def open_menu(pipeline, args):
    run_menu(pipeline)
    return True

def list_playlists(pipeline, args):
    show_playlists(pipeline.playlists())
    return True

def export_songs(pipeline, args):
    playlist = pipeline.export_liked_songs(args.limit) if args.liked_songs else pipeline.export(args.playlist)
    logger.info(f"Next: spotyt search {shlex.quote(args.playlist or playlist.name)}")
    return True

def find_videos(pipeline, args):
    if not args.missing:
        pipeline.search(pipeline.load_export(args.playlist))
        return True
    playlist = _earlier_songs(pipeline, args)
    if playlist:
        pipeline.search_missing(playlist)
    return bool(playlist)

def download_songs(pipeline, args):
    playlist = pipeline.load(args.playlist)
    return show_downloads(playlist, pipeline.download(playlist))

def improve_covers(pipeline, args):
    playlist = _earlier_songs(pipeline, args)
    return bool(playlist) and show_covers(pipeline.update_covers(playlist, on_progress=show_cover))

def add_words(pipeline, args):
    playlist = _earlier_songs(pipeline, args)
    return bool(playlist) and show_lyrics(pipeline.add_lyrics(playlist, args.again, show_song_lyrics))

def change_sound(pipeline, args):
    playlist = _earlier_songs(pipeline, args)
    return bool(playlist) and run_sound(pipeline, playlist, args)

def rename_files(pipeline, args):
    playlist = _earlier_songs(pipeline, args)
    return bool(playlist) and run_rename(pipeline, playlist, args)

def complete_details(pipeline, args):
    playlist = _earlier_songs(pipeline, args)
    return bool(playlist) and show_details(pipeline.add_details(playlist))

def update_songs(pipeline, args):
    playlist = _earlier_songs(pipeline, args)
    return bool(playlist) and run_update(pipeline, playlist, args)

def check_files(pipeline, args):
    playlist = _earlier_songs(pipeline, args)
    return bool(playlist) and show_check(pipeline.check(playlist, on_progress=show_checked_song))

def push_playlist(pipeline, args):
    return show_push(pipeline.push(pipeline.load(args.playlist), args.privacy, title=args.title))

def run_steps(pipeline, args):
    if args.liked_songs:
        return show_downloads(*pipeline.run_liked_songs(args.limit, fresh=args.fresh))
    return show_downloads(*pipeline.run(args.playlist, fresh=args.fresh))

def sync_songs(pipeline, args):
    if args.preview:
        playlist = _earlier_songs(pipeline, args)
        return bool(playlist) and show_new_songs(pipeline.new_songs(playlist))
    return show_downloads(*(pipeline.sync_liked_songs() if args.liked_songs else pipeline.sync(args.playlist)))

def show_status(pipeline, args):
    earlier = pipeline.earlier_liked_songs() if args.liked_songs else pipeline.earlier_run(args.playlist)
    if earlier or not args.liked_songs:
        logger.info(f"Name: {earlier.name if earlier else pipeline.name_of(args.playlist)}")
    logger.info(f"Earlier run: {len(earlier.songs)} songs" if earlier else "Earlier run: none")
    if earlier:
        show_unusual_options(earlier)
    return True

def explain_options(pipeline, args):
    if args.playlist and args.liked_songs:
        logger.error("Choose either a playlist or --liked-songs")
        return False
    if not (args.playlist or args.liked_songs):
        return show_options()
    playlist = pipeline.earlier_liked_songs() if args.liked_songs else pipeline.earlier_run(args.playlist)
    if not playlist:
        logger.error("There is no earlier run")
        return False
    return show_options(playlist)

def explain_presets(pipeline, args):
    return show_presets(args.delete)

def main():
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] or ["menu"])
    check_choice(parser, args)
    options = check_options(parser, args)
    setup_logging("spotyt", level="DEBUG" if args.debug else "INFO", quiet=args.quiet)
    logger.debug(f"Arguments: {vars(args)}")
    # Finds the yt-dlp installed with this command, if there is no other one
    os.environ["PATH"] += os.pathsep + os.path.dirname(sys.executable)
    try:
        pipeline = Pipeline(args.output_dir, getattr(args, "threads", DEFAULT_THREADS), preset=use_preset(args), **options)
        success = args.action(pipeline, args)
    except KeyboardInterrupt:
        logger.warning("Stopped. Downloaded songs are kept")
        sys.exit(1)
    except Exception as e:
        logger.error(describe_error(e))
        logger.debug("Details:", exc_info=True)
        sys.exit(1)
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()
