import sys
import os
import json
import argparse
from dotenv import load_dotenv

from spotyt.youtube.auth import get_youtube_client
from spotyt.youtube.playlists import create_playlist, add_video_to_playlist

# Import CLI utilities for standardized argument parsing
from spotyt.cli.common import create_standard_parser, add_common_arguments, COMMON_EPILOGS

# Initialize logger (will be configured in main())
logger = None

load_dotenv()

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

def run_cli_mode(args):
    """Run in CLI mode with provided arguments"""
    # Validate input file
    if not os.path.isfile(args.input):
        logger.error(f"Input file not found: {args.input}")
        return False

    # Load enriched data
    try:
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        logger.error(f"Failed to load JSON: {e}")
        return False

    # Extract YouTube video IDs
    video_ids = [
        entry["youtube"]["id"]["videoId"]
        for entry in data
        if entry.get("youtube") and entry["youtube"].get("id") and entry["youtube"]["id"].get("videoId")
    ]

    if not video_ids:
        logger.error("No valid video IDs found in the file.")
        return False

    logger.info(f"Found {len(video_ids)} videos to add to playlist")

    # Auth
    try:
        yt = get_youtube_client()
    except Exception as e:
        logger.error(f"YouTube authentication failed: {e}")
        return False

    # Create playlist
    try:
        playlist_id = create_playlist(yt, args.title, args.privacy)
        playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}"
        logger.info(f"✓ Playlist created: {playlist_url}")
    except Exception as e:
        logger.error(f"Failed to create playlist: {e}")
        return False

    # Push videos
    logger.info(f"Adding {len(video_ids)} videos to playlist...")
    push_count = 0
    failed_count = 0
    
    for i, video_id in enumerate(video_ids, 1):
        logger.info(f"[{i}/{len(video_ids)}] Adding: https://www.youtube.com/watch?v={video_id}")
        # Returns None if YouTube rejected the video
        if add_video_to_playlist(yt, playlist_id, video_id) is not None:
            push_count += 1
        else:
            failed_count += 1

    print(f"\n=== Summary ===")
    print(f" Success: {push_count} videos added")
    if failed_count > 0:
        print(f" Failed: {failed_count} videos")
    print(f" Playlist URL: {playlist_url}")
    print(f" Total API queries: {1 + len(video_ids)}")  # 1 for create + N adds
    
    return True

def run_interactive_mode():
    """Run in interactive menu mode"""
    # Input file
    input_path = input("Enter path to enriched JSON file: ").strip()
    if not os.path.isfile(input_path):
        logger.error(" Input file not found.")
        return

    # Title + privacy
    playlist_title = input("Enter playlist title: ").strip()
    privacy_status = prompt_privacy_status()

    # Load enriched data
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Extract YouTube video IDs
    video_ids = [
        entry["youtube"]["id"]["videoId"]
        for entry in data
        if entry.get("youtube") and entry["youtube"].get("id") and entry["youtube"]["id"].get("videoId")
    ]

    if not video_ids:
        logger.error(" No valid video IDs found in the file.")
        return

    # Auth
    yt = get_youtube_client()

    # Create playlist
    playlist_id = create_playlist(yt, playlist_title, privacy_status)
    logger.info(f" Playlist created: https://www.youtube.com/playlist?list={playlist_id}")

    # Push videos
    logger.info("Adding videos to playlist...")
    logger.info(f"Adding videos to playlist...")
    push_count = 0
    for i, video_id in enumerate(video_ids, 1):
        logger.debug(f"PUSH {i}/{len(video_ids)} Adding video: https://www.youtube.com/watch?v={video_id}")
        logger.info(f"[{i}/{len(video_ids)}] Adding video: https://www.youtube.com/watch?v={video_id}")
        if add_video_to_playlist(yt, playlist_id, video_id) is not None:
            push_count += 1

    logger.info(f" Done! {push_count} of {len(video_ids)} videos added.")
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
                logger.error("ERROR: For CLI mode, both --input and --title are required")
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
