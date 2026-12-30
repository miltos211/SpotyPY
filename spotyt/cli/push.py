"""The push command: arguments, menu and summary."""
import sys
import os

from spotyt.store import load_tracks
from spotyt.youtube.auth import connect_youtube
from spotyt.youtube.playlists import add_videos, create_playlist, get_video_ids

# Import CLI utilities for standardized argument parsing
from spotyt.cli.common import create_standard_parser, add_common_arguments, COMMON_EPILOGS

# Initialize logger (will be configured in main())
logger = None

def print_privacy_menu():
    print("\n=== Playlist Privacy Options ===")
    print("1. private")
    print("2. unlisted")
    print("3. public")

def prompt_privacy_status():
    options = {
        "1": "private",
        "2": "unlisted",
        "3": "public",
        "private": "private",
        "unlisted": "unlisted",
        "public": "public"
    }
    while True:
        print_privacy_menu()
        choice = input("Choose privacy setting [1/2/3 or word]: ").strip().lower()
        if choice in options:
            return options[choice]
        print(" Invalid option. Try again.")

def parse_arguments():
    """Parse command line arguments"""
    epilog = COMMON_EPILOGS.get("uploader", '''
Examples:
  python yt_PushMK1.py                                           # Interactive mode
  python yt_PushMK1.py -i enriched.json -t "My Playlist"        # Create private playlist
  python yt_PushMK1.py -i enriched.json -t "Public Songs" --privacy public
  python yt_PushMK1.py --input enriched.json --title "My Mix" --privacy unlisted --debug
        ''').format(script="yt_PushMK1.py")
    
    parser = create_standard_parser(
        description='Create YouTube playlists from enriched JSON data',
        epilog=epilog
    )
    
    # Add common arguments (input, quiet, debug)
    add_common_arguments(parser, script_type="input")
    
    # Add script-specific arguments
    parser.add_argument('-t', '--title', type=str,
                        help='YouTube playlist title')
    
    parser.add_argument('-p', '--privacy', type=str, 
                        choices=['private', 'unlisted', 'public'],
                        default='private',
                        help='Playlist privacy setting (default: private)')
    
    return parser.parse_args()

def print_push_summary(added, total, playlist_url):
    print(f"\n=== Summary ===")
    print(f" Success: {added} videos added")
    if added < total:
        print(f" Failed: {total - added} videos")
    print(f" Playlist URL: {playlist_url}")
    print(f" Total API queries: {1 + total}")  # 1 for create + N adds

def run_cli_mode(args):
    """Run in CLI mode with provided arguments"""
    if not os.path.isfile(args.input):
        logger.error(f"Input file not found: {args.input}")
        return False

    entries = load_tracks(args.input)
    if entries is None:
        return False

    video_ids = get_video_ids(entries)
    if not video_ids:
        logger.error("No valid video IDs found in the file.")
        return False
    logger.info(f"Found {len(video_ids)} videos to add to playlist")

    try:
        yt = connect_youtube()
    except Exception as e:
        logger.error(f"YouTube authentication failed: {e}")
        return False

    try:
        playlist_id = create_playlist(yt, args.title, args.privacy)
    except Exception as e:
        logger.error(f"Failed to create playlist: {e}")
        return False
    playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}"
    logger.info(f"✓ Playlist created: {playlist_url}")

    logger.info(f"Adding {len(video_ids)} videos to playlist...")
    added = add_videos(yt, playlist_id, video_ids)
    print_push_summary(added, len(video_ids), playlist_url)
    return True

def run_interactive_mode():
    """Run in interactive menu mode"""
    input_path = input("Enter path to enriched JSON file: ").strip()
    if not os.path.isfile(input_path):
        logger.error(" Input file not found.")
        return

    playlist_title = input("Enter playlist title: ").strip()
    privacy_status = prompt_privacy_status()

    entries = load_tracks(input_path)
    if entries is None:
        return

    video_ids = get_video_ids(entries)
    if not video_ids:
        logger.error(" No valid video IDs found in the file.")
        return

    yt = connect_youtube()
    playlist_id = create_playlist(yt, playlist_title, privacy_status)
    logger.info(f" Playlist created: https://www.youtube.com/playlist?list={playlist_id}")

    logger.info("Adding videos to playlist...")
    added = add_videos(yt, playlist_id, video_ids)
    logger.info(f" Done! {added} of {len(video_ids)} videos added.")
    logger.debug(f"Total YouTube API queries: {1 + len(video_ids)}")  # 1 for create + N adds

def main():
    global logger
    args = parse_arguments()
    
    # Initialize logger with configurable debug level
    from spotyt.log import setup_logging, LoggerAdapter
    log_level = "DEBUG" if args.debug else "INFO"
    setup_logging("yt_push", level=log_level, quiet=args.quiet)
    logger = LoggerAdapter("yt_push")
    
    logger.info("YouTube Playlist Creator started")
    logger.debug(f"Arguments: {vars(args)}")
    
    try:
        # Check if CLI arguments were provided
        if args.input and args.title:
            # CLI mode
            logger.info("Running in CLI mode")
            success = run_cli_mode(args)
            logger.info(f"CLI mode completed: {'success' if success else 'failure'}")
            sys.exit(0 if success else 1)
        else:
            # Interactive mode (if missing required args for CLI)
            if args.input or args.title:
                logger.error("For CLI mode, both --input and --title are required")
                logger.info("Run without arguments for interactive mode")
                sys.exit(1)
            
            # Interactive mode
            logger.info("Running in interactive mode")
            run_interactive_mode()
    except KeyboardInterrupt:
        logger.info("Application interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
