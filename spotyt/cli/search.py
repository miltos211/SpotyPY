"""The search command: arguments, menu and summary."""
import sys
import os
import time
from typing import List, Dict, Any

from spotyt.cli.common import add_common_arguments, validate_thread_count, create_standard_parser, describe_error, COMMON_EPILOGS
from spotyt.cli.paths import validate_input_file, validate_output_file
from spotyt.config import DEFAULT_THREADS, MAX_THREADS
from spotyt.errors import SpotytError
from spotyt.store import load_tracks, save_tracks
from spotyt.youtube.matching import match_sequential, match_threaded
from spotyt.youtube.music import connect_youtube_music

# Initialize logger
logger = None

def print_summary(enriched_tracks: List[Dict[str, Any]]):
    """Print summary statistics"""
    total = len(enriched_tracks)
    found = sum(1 for track in enriched_tracks if track.get('youtube') is not None)
    missing = total - found
    
    print(f"\nSummary:")
    print(f"  Found YouTube matches: {found}")
    print(f"  No matches found: {missing}")
    print(f"  Success rate: {(found/total*100):.1f}%")

def print_menu():
    """Print menu options"""
    print("\n=== YouTube Music Search & Enrichment ===")
    print("1. Process with multithreading (faster)")
    print("2. Process sequentially (original method)")
    print("0. Exit")

def prompt_thread_count():
    """Ask user for number of threads to use"""
    while True:
        try:
            count = input(f"Number of concurrent searches (1-{MAX_THREADS}, default {DEFAULT_THREADS}): ").strip()
            if not count:
                return DEFAULT_THREADS
            count = int(count)
            if 1 <= count <= MAX_THREADS:
                return count
            print(f" Please enter a number between 1 and {MAX_THREADS}.")
        except ValueError:
            print(" Please enter a valid number.")

def parse_arguments():
    """Parse command line arguments"""
    epilog = COMMON_EPILOGS["processor"].format(script="python -m spotyt.cli.search")
    parser = create_standard_parser(
        description='Search YouTube Music for Spotify tracks and create enriched JSON',
        epilog=epilog
    )
    
    # Add common arguments (input, output, threads, quiet, debug)
    add_common_arguments(parser, script_type="io")
    
    return parser.parse_args()

def match_and_save(tracks, yt, thread_count, output_path):
    """Find the videos, save the enriched JSON and print the summary"""
    start_time = time.time()
    if thread_count == 0:
        entries = match_sequential(tracks, yt)
    else:
        entries = match_threaded(tracks, yt, thread_count)
    duration = time.time() - start_time

    save_tracks(entries, str(output_path))
    print_summary(entries)
    print(f"\nProcessing completed in {duration:.2f} seconds")
    print(f"Saved enriched data to: {output_path}")
    print(f"Ready for use with python -m spotyt.cli.download!")

def get_output_path(args, input_path):
    """Returns None if the output file can't be written. Default: enriched_output.json next to the input"""
    is_valid, output_path, error = validate_output_file(args.output or input_path.parent / "enriched_output.json")
    if not is_valid:
        logger.error(f"Invalid output file: {error}" if args.output else f"Cannot create default output file: {error}")
        return None
    logger.debug(f"Validated output path: {output_path}")
    return output_path

def run_cli_mode(args):
    """Run in CLI mode with provided arguments"""
    is_valid, input_path, error = validate_input_file(args.input, extensions=['.json'])
    if not is_valid:
        logger.error(f"Invalid input file: {error}")
        return False

    try:
        tracks = load_tracks(str(input_path))
        if len(tracks) == 0:
            logger.error("No tracks found in the input file")
            return False
        logger.info(f"Loaded {len(tracks)} tracks from {input_path}")

        yt = connect_youtube_music()
        output_path = get_output_path(args, input_path)
        if not output_path:
            return False

        is_valid, error = validate_thread_count(args.threads)
        if not is_valid:
            print(f"ERROR: {error}")
            return False

        how = f"with {args.threads} threads" if args.threads else "sequentially"
        print(f"Starting YouTube Music enrichment for {len(tracks)} tracks {how}...")
        match_and_save(tracks, yt, args.threads, output_path)
    except SpotytError as e:
        logger.error(str(e))
        return False
    logger.info(f"Successfully saved {len(tracks)} enriched tracks to {output_path}")
    return True

def run_interactive_mode():
    """Run in interactive menu mode"""
    while True:
        print_menu()
        choice = input("Choose processing method: ").strip()

        if choice == "0":
            print("Goodbye!")
            break
        elif choice not in ["1", "2"]:
            print("Invalid option. Try again.")
            continue

        filepath = input("Enter path to Spotify JSON file: ").strip()
        if not os.path.isfile(filepath):
            print("ERROR: File not found.")
            continue

        try:
            tracks = load_tracks(filepath)
            if len(tracks) == 0:
                print("ERROR: No tracks found in the input.")
                continue
            print(f"Loaded {len(tracks)} tracks from {filepath}")

            yt = connect_youtube_music()
            thread_count = prompt_thread_count() if choice == "1" else 0
            how = f"with {thread_count} threads" if thread_count else "sequentially"
            print(f"\nStarting YouTube Music enrichment for {len(tracks)} tracks {how}...\n")
            match_and_save(tracks, yt, thread_count, os.path.join(os.path.dirname(filepath), "enriched_output.json"))
        except SpotytError as e:
            logger.error(str(e))
            continue

        another = input("\nProcess another file? (y/n): ").strip().lower()
        if another not in ['y', 'yes']:
            break

def main():
    global logger
    args = parse_arguments()
    
    # Initialize logger with configurable debug level
    from spotyt.log import setup_logging, LoggerAdapter
    log_level = "DEBUG" if args.debug else "INFO"
    setup_logging("yt_search", level=log_level, quiet=args.quiet)
    logger = LoggerAdapter("yt_search")
    
    logger.info("YouTube Music Search & Enrichment started")
    logger.debug(f"Arguments: {vars(args)}")
    
    try:
        # Check if CLI arguments were provided
        if args.input:
            # CLI mode
            logger.info("Running in CLI mode")
            success = run_cli_mode(args)
            logger.info(f"CLI mode completed: {'success' if success else 'failure'}")
            sys.exit(0 if success else 1)
        else:
            # Interactive mode
            logger.info("Running in interactive mode")
            run_interactive_mode()
    except KeyboardInterrupt:
        logger.info("Application interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(describe_error(e))
        sys.exit(1)

if __name__ == "__main__":
    main()
