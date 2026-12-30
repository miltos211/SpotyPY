"""The search command: arguments, menu and summary."""
import sys
import os
import json
import time
from typing import List, Dict, Any

from spotyt.cli.common import add_common_arguments, validate_thread_count, create_standard_parser, COMMON_EPILOGS
from spotyt.cli.paths import validate_input_file, validate_output_file
from spotyt.youtube.matching import enrich_tracks_with_youtube_music_sequential, enrich_tracks_with_youtube_music_threaded
from spotyt.youtube.music import setup_ytmusic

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
            count = input("Number of concurrent searches (1-8, default 3): ").strip()
            if not count:
                return 3
            count = int(count)
            if 1 <= count <= 8:
                return count
            print(" Please enter a number between 1 and 8.")
        except ValueError:
            print(" Please enter a valid number.")

def parse_arguments():
    """Parse command line arguments"""
    epilog = COMMON_EPILOGS["processor"].format(script="yt_searchtMK1.py")
    parser = create_standard_parser(
        description='Search YouTube Music for Spotify tracks and create enriched JSON',
        epilog=epilog
    )
    
    # Add common arguments (input, output, threads, quiet, debug)
    add_common_arguments(parser, script_type="io")
    
    return parser.parse_args()

def run_cli_mode(args):
    """Run in CLI mode with provided arguments"""
    # Validate input file
    is_valid, input_path, error = validate_input_file(args.input, extensions=['.json'])
    if not is_valid:
        logger.error(f"Invalid input file: {error}")
        return False
    
    logger.debug(f"Validated input file: {input_path}")
    
    # Load Spotify tracks
    try:
        with input_path.open("r", encoding="utf-8") as f:
            all_tracks = json.load(f)
    except Exception as e:
        logger.error(f"Failed to load JSON: {e}")
        return False
    
    if len(all_tracks) == 0:
        logger.error("No tracks found in the input file")
        return False
    
    logger.info(f"Loaded {len(all_tracks)} tracks from {input_path}")
    
    # Setup YouTube Music API
    yt = setup_ytmusic()
    if not yt:
        return False
    
    # Determine and validate output path
    if args.output:
        is_valid, output_path, error = validate_output_file(args.output)
        if not is_valid:
            logger.error(f"Invalid output file: {error}")
            return False
    else:
        # Default to enriched_output.json in same directory as input
        default_output = input_path.parent / "enriched_output.json"
        is_valid, output_path, error = validate_output_file(default_output)
        if not is_valid:
            logger.error(f"Cannot create default output file: {error}")
            return False
    
    logger.debug(f"Validated output path: {output_path}")
    
    # Validate thread count
    thread_count = args.threads
    is_valid, error = validate_thread_count(thread_count, max_threads=8)
    if not is_valid:
        print(f"ERROR: {error}")
        return False
    
    # Process tracks
    start_time = time.time()
    
    if thread_count == 0:
        print(f"Starting YouTube Music enrichment for {len(all_tracks)} tracks sequentially...")
        enriched_tracks = enrich_tracks_with_youtube_music_sequential(all_tracks, yt, verbose=not args.quiet)
    else:
        print(f"Starting YouTube Music enrichment for {len(all_tracks)} tracks with {thread_count} threads...")
        enriched_tracks = enrich_tracks_with_youtube_music_threaded(all_tracks, yt, thread_count)
    
    end_time = time.time()
    duration = end_time - start_time
    
    # Save enriched data
    try:
        with output_path.open("w", encoding="utf-8") as f:
            json.dump(enriched_tracks, f, ensure_ascii=False, indent=2)
        
        print_summary(enriched_tracks)
        print(f"\nProcessing completed in {duration:.2f} seconds")
        print(f"Saved enriched data to: {output_path}")
        print(f"Ready for use with yt_FetchMK1.py!")
        logger.info(f"Successfully saved {len(enriched_tracks)} enriched tracks to {output_path}")
        return True
        
    except Exception as e:
        logger.error(f"Failed to save output: {e}")
        return False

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
        
        # Get input file
        filepath = input("Enter path to Spotify JSON file: ").strip()
        
        if not os.path.isfile(filepath):
            print("ERROR: File not found.")
            continue
        
        # Load Spotify tracks
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                all_tracks = json.load(f)
        except Exception as e:
            print(f"ERROR: Failed to load JSON: {e}")
            continue
        
        if len(all_tracks) == 0:
            print("ERROR: No tracks found in the input.")
            continue
        
        print(f"Loaded {len(all_tracks)} tracks from {filepath}")
        
        # Setup YouTube Music API
        yt = setup_ytmusic()
        if not yt:
            continue
        
        # Get threading option for choice 1
        if choice == "1":
            thread_count = prompt_thread_count()
            print(f"\nStarting YouTube Music enrichment for {len(all_tracks)} tracks with {thread_count} threads...\n")
        else:
            print(f"\nStarting YouTube Music enrichment for {len(all_tracks)} tracks sequentially...\n")
        
        # Record start time
        start_time = time.time()
        
        # Enrich tracks based on choice
        if choice == "1":
            enriched_tracks = enrich_tracks_with_youtube_music_threaded(all_tracks, yt, thread_count)
        else:
            enriched_tracks = enrich_tracks_with_youtube_music_sequential(all_tracks, yt, verbose=True)
        
        # Record end time
        end_time = time.time()
        duration = end_time - start_time
        
        # Output file path (same directory as input)
        output_path = os.path.join(os.path.dirname(filepath), "enriched_output.json")
        
        # Save enriched data
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(enriched_tracks, f, ensure_ascii=False, indent=2)
            
            print_summary(enriched_tracks)
            print(f"\nProcessing completed in {duration:.2f} seconds")
            print(f"Saved enriched data to: {output_path}")
            print(f"Ready for use with yt_FetchMK1.py!")
            
        except Exception as e:
            print(f"ERROR: Failed to save output: {e}")
        
        # Ask if user wants to process another file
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
        logger.error(f"Unexpected error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
