"""The export command: arguments and menu."""
import sys

from spotyt.cli.common import create_standard_parser, COMMON_EPILOGS
from spotyt.cli.paths import validate_output_file
from spotyt.spotify.auth import connect_spotify
from spotyt.spotify.playlists import find_playlist, get_playlists
from spotyt.spotify.tracks import get_liked_songs, get_playlist_tracks, liked_songs_path
from spotyt.spotify.utils import extract_playlist_id

# Initialize logger
logger = None

def print_menu():
    print("\n=== Spotify Playlist Exporter ===")
    print("1. Show all playlists")
    print("2. Export a playlist")
    print("3. Export liked songs")
    print("0. Exit")

def parse_arguments():
    """Parse command line arguments"""
    epilog = COMMON_EPILOGS["exporter"].format(script="spoty_exporter_MK1.py")
    parser = create_standard_parser(
        description='Export Spotify playlists to JSON format',
        epilog=epilog
    )
    
    parser.add_argument('-l', '--list', action='store_true',
                        help='List all playlists and exit')
    
    parser.add_argument('-p', '--playlist', type=str,
                        help='Playlist name, index, ID, or URL to export')
    
    parser.add_argument('-o', '--output', type=str,
                        help='Output JSON file path (e.g., out/playlist.json)')
    
    parser.add_argument('--playlist-url', type=str,
                        help='Direct Spotify playlist URL')
    
    parser.add_argument('--playlist-id', type=str,
                        help='Direct Spotify playlist ID')
    
    parser.add_argument('--liked-songs', action='store_true',
                        help='Export liked songs instead of playlist')
    
    parser.add_argument('--test-limit', type=int, 
                        help='Limit number of tracks for testing (useful for liked songs)')
    
    # Add debug and quiet flags for consistent logging control
    parser.add_argument('--debug', action='store_true',
                        help='Enable detailed debug logging (default: INFO level)')
    parser.add_argument('-q', '--quiet', action='store_true',
                        help='Suppress verbose output')
    
    return parser.parse_args()

def try_to_connect():
    """Returns None if the login fails"""
    try:
        return connect_spotify()
    except Exception as e:
        logger.error(f"Failed to authenticate with Spotify: {e}")
        return None

def fetch_playlists(sp):
    """Returns None if Spotify can't be read"""
    logger.debug("Fetching user playlists")
    result = get_playlists(sp)
    if result["status"] != 200:
        logger.error(f"Failed to fetch playlists: {result['error']}")
        return None
    logger.debug(f"Found {result['count']} playlists")
    return result["playlists"]

def show_playlists(playlists):
    logger.info(f"You have {len(playlists)} playlists:\n")
    for i, pl in enumerate(playlists, 1):
        logger.info(f"{i}. {pl['name']} ({pl['tracks']} tracks)")  # start.sh reads this line

def check_output_path(path):
    """Returns None if the file can't be written"""
    is_valid, output_path, error = validate_output_file(path)
    if not is_valid:
        logger.error(f"Invalid output path: {error}")
        return None
    logger.debug(f"Validated output path: {output_path}")
    return output_path

def get_liked_songs_path():
    _, json_path = liked_songs_path()
    logger.info(f"Using auto-generated path: {json_path}")
    return json_path

def export_playlist(sp, playlist_id, output_path):
    result = get_playlist_tracks(sp, playlist_id, export_path=str(output_path))
    if result["status"] != 200:
        logger.error(f"Failed to export: {result['error']}")
        return False
    logger.success(f"Exported {len(result['tracks'])} tracks to {output_path}")
    return True

def export_liked_songs(sp, output_path, test_limit):
    result = get_liked_songs(sp, export_path=str(output_path), test_limit=test_limit)
    if result["status"] != 200:
        logger.error(f"Failed to export liked songs: {result['error']}")
        return False
    limited = " (test limited)" if test_limit else ""
    logger.success(f"Exported {len(result['tracks'])} liked songs{limited} to {output_path}")
    return True

def get_playlist_id(args, playlists):
    """The playlist chosen in the arguments. Returns None if there is none"""
    if args.playlist_id:
        logger.debug(f"Using provided playlist ID: {args.playlist_id}")
        return args.playlist_id

    if args.playlist_url:
        playlist_id = extract_playlist_id(args.playlist_url)
        problem = "Could not extract playlist ID from URL"
    elif args.playlist:
        playlist_id = find_playlist(args.playlist, playlists)
        problem = f"Playlist not found: {args.playlist}"
    else:
        playlist_id = None
        problem = "Must specify playlist (-p, --playlist-url, or --playlist-id)"

    if not playlist_id:
        logger.error(problem)
        return None
    logger.debug(f"Found playlist ID: {playlist_id}")
    return playlist_id

def run_cli_mode(args):
    """Run in CLI mode with provided arguments"""
    logger.info("Starting CLI mode")
    sp = try_to_connect()
    if not sp:
        return False
    playlists = fetch_playlists(sp)
    if playlists is None:
        return False

    if args.list:
        logger.info(f"Listing {len(playlists)} playlists")
        show_playlists(playlists)
        return True

    if args.liked_songs:
        logger.info("Exporting liked songs")
        output_path = check_output_path(args.output) if args.output else get_liked_songs_path()
        return bool(output_path) and export_liked_songs(sp, output_path, args.test_limit)

    if not args.output:
        logger.error("Output file (-o/--output) is required for export")
        return False
    output_path = check_output_path(args.output)
    if not output_path:
        return False
    playlist_id = get_playlist_id(args, playlists)
    if not playlist_id:
        return False

    logger.info(f"Exporting playlist to {output_path}")
    return export_playlist(sp, playlist_id, output_path)

def ask_for_playlist(sp, playlists):
    """Menu option 2"""
    if playlists is None:
        logger.warning(" Please run option 1 first to fetch your playlists.")
        return

    selection = input("Enter playlist name, URL, ID, or index: ").strip()
    logger.debug(f"User selected playlist: {selection}")
    playlist_id = find_playlist(selection, playlists)
    if not playlist_id:
        logger.warning(f"Playlist not found: {selection}")
        return

    output_path = check_output_path(input("Enter path to export JSON file (e.g. `out/playlist.json`): ").strip())
    if output_path:
        logger.info(f"Exporting playlist {playlist_id} to {output_path}")
        export_playlist(sp, playlist_id, output_path)

def ask_for_liked_songs(sp):
    """Menu option 3"""
    logger.info("User chose to export liked songs")
    limit = input("Enter test limit (number of songs) or press Enter for all: ").strip()
    test_limit = int(limit) if limit.isdigit() else None
    if test_limit is not None:
        logger.debug(f"User set test limit: {test_limit}")
    export_liked_songs(sp, get_liked_songs_path(), test_limit)

def run_interactive_mode():
    """Run in interactive menu mode"""
    logger.info("Starting interactive mode")
    sp = try_to_connect()
    if not sp:
        return

    playlists = None
    while True:
        print_menu()
        choice = input("Choose an option: ").strip()
        logger.debug(f"User selected option: {choice}")

        if choice == "1":
            fetched = fetch_playlists(sp)
            if fetched is not None:
                playlists = fetched
                show_playlists(playlists)
        elif choice == "2":
            ask_for_playlist(sp, playlists)
        elif choice == "3":
            ask_for_liked_songs(sp)
        elif choice == "0":
            logger.info("User chose to exit")
            print(" Goodbye!")
            break
        else:
            logger.debug(f"Invalid option selected: {choice}")
            print(" Invalid option. Try again.")

def main():
    global logger
    args = parse_arguments()
    
    # Initialize logger with configurable debug level
    from spotyt.log import setup_logging, LoggerAdapter
    log_level = "DEBUG" if args.debug else "INFO"
    setup_logging("spoty_exporter", level=log_level, quiet=args.quiet)
    logger = LoggerAdapter("spoty_exporter")
    
    logger.debug("Application started")
    logger.debug(f"Arguments: {vars(args)}")
    
    try:
        # Check if any CLI arguments were provided
        if any([args.list, args.playlist, args.playlist_url, args.playlist_id, args.output, args.liked_songs]):
            # CLI mode
            logger.info("Running in CLI mode")
            success = run_cli_mode(args)
            logger.info(f"CLI mode completed with status: {'success' if success else 'failure'}")
            sys.exit(0 if success else 1)
        else:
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
