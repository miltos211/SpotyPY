"""The spotyt command: every step of Pipeline from the command line."""
import argparse
import os
import shlex
import sys

from spotyt.cli.common import add_common_arguments, create_standard_parser, describe_error
from spotyt.config import DEFAULT_THREADS, MAX_THREADS
from spotyt.log import get_logger, setup_logging
from spotyt.pipeline import Pipeline

logger = get_logger("spotyt")

EXAMPLES = """
Examples:
  spotyt list                          # Your playlists, with their numbers
  spotyt run "My Playlist"             # Export, search and download. Continues an earlier run
  spotyt run 12 --fresh                # Playlist number 12, with songs added since the last run
  spotyt run --liked-songs --limit 5   # Your 5 newest liked songs
  spotyt push "My Playlist"            # Create the playlist on YouTube
  spotyt status "My Playlist"          # What its files are called, and if there is an earlier run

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

def build_parser():
    shared = argparse.ArgumentParser(add_help=False)
    add_common_arguments(shared)
    shared.add_argument("-o", "--output-dir", default=".", help="Folder for out/ and songs/ (default: the current folder)")
    threads = argparse.ArgumentParser(add_help=False)
    threads.add_argument("-t", "--threads", type=int, choices=range(MAX_THREADS + 1), default=DEFAULT_THREADS, metavar="N",
                         help=f"Songs handled at the same time, 0-{MAX_THREADS}. 0 means one by one (default: {DEFAULT_THREADS})")

    parser = create_standard_parser("Move Spotify playlists to YouTube", EXAMPLES)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, action, text, *parents):
        command = commands.add_parser(name, help=text, description=text, parents=[shared, *parents])
        command.set_defaults(action=action)
        return command

    add("list", list_playlists, "Show your playlists")
    add_playlist(add("export", export_songs, "Save the songs of a playlist"), liked_songs=True, limit=True)
    add_playlist(add("search", search_videos, "Find the YouTube videos of an exported playlist", threads))
    add_playlist(add("download", download_songs, "Download the songs of a searched playlist", threads))
    push = add("push", push_playlist, "Create the playlist on YouTube")
    add_playlist(push)
    push.add_argument("-p", "--privacy", choices=["private", "unlisted", "public"], default="private", help="default: private")
    push.add_argument("--title", help="Default: the name of the files")
    run = add("run", run_steps, "Export, search and download. Continues an earlier run", threads)
    add_playlist(run, liked_songs=True, limit=True)
    run.add_argument("--fresh", action="store_true", help="Export and search again. Songs already downloaded are kept")
    add_playlist(add("status", show_status, "Show the name of the files, and if there is an earlier run"), liked_songs=True)
    return parser

def check_choice(parser, args):
    """Either a playlist or the liked songs"""
    if "liked_songs" not in args:
        return
    if bool(args.playlist) == args.liked_songs:
        parser.error("choose either a playlist or --liked-songs")
    if getattr(args, "limit", None) and not args.liked_songs:
        parser.error("--limit only works with --liked-songs")

# What each command does. Returns False if it failed

def list_playlists(pipeline, args):
    for number, playlist in enumerate(pipeline.playlists(), 1):
        logger.info(f"{number}. {playlist['name']} ({playlist['tracks']} tracks)")
    return True

def export_songs(pipeline, args):
    playlist = pipeline.export_liked_songs(args.limit) if args.liked_songs else pipeline.export(args.playlist)
    logger.info(f"Next: spotyt search {shlex.quote(args.playlist or playlist.name)}")
    return True

def search_videos(pipeline, args):
    pipeline.search(pipeline.load_export(args.playlist))
    return True

def download_songs(pipeline, args):
    playlist = pipeline.load(args.playlist)
    return show_downloads(playlist, pipeline.download(playlist))

def push_playlist(pipeline, args):
    result = pipeline.push(pipeline.load(args.playlist), args.privacy, title=args.title)
    logger.info(f"Added: {result['added']}, failed: {result['failed']}, left out by the quota: {result['left']}")
    logger.info(f"Playlist: {result['url']}")
    return result["added"] > 0 and result["left"] == 0

def run_steps(pipeline, args):
    if args.liked_songs:
        return show_downloads(*pipeline.run_liked_songs(args.limit, fresh=args.fresh))
    return show_downloads(*pipeline.run(args.playlist, fresh=args.fresh))

def show_status(pipeline, args):
    earlier = pipeline.earlier_liked_songs() if args.liked_songs else pipeline.earlier_run(args.playlist)
    # start.sh reads these lines
    if earlier or not args.liked_songs:
        logger.info(f"Name: {earlier.name if earlier else pipeline.name_of(args.playlist)}")
    logger.info(f"Earlier run: {len(earlier.songs)} songs" if earlier else "Earlier run: none")
    return True

def show_downloads(playlist, counts):
    logger.info(f"Downloaded: {counts['success']}, already there or skipped: {counts['skipped']}, failed: {counts['failed']}")
    if counts["metadata_failed"]:
        logger.warning(f"Downloaded without tags: {counts['metadata_failed']}")
    logger.info(f"Songs: {playlist.songs_folder}")
    return counts["success"] > 0 or counts["skipped"] > 0

def main():
    parser = build_parser()
    args = parser.parse_args()
    check_choice(parser, args)
    setup_logging("spotyt", level="DEBUG" if args.debug else "INFO", quiet=args.quiet)
    logger.debug(f"Arguments: {vars(args)}")
    # Finds the yt-dlp installed with this command, if there is no other one
    os.environ["PATH"] += os.pathsep + os.path.dirname(sys.executable)
    try:
        pipeline = Pipeline(args.output_dir, getattr(args, "threads", DEFAULT_THREADS))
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
