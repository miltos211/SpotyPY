"""The download command: arguments, menu and summary."""
import sys
import os
import time

from spotyt.cli.common import add_common_arguments, validate_thread_count, create_standard_parser, COMMON_EPILOGS
from spotyt.cli.paths import validate_input_file, validate_directory
from spotyt.download.pool import process_songs_sequential, process_songs_threaded
from spotyt.download.ytdlp import ensure_output_dir
from spotyt.store import load_enriched_json

# Initialize logger
logger = None

def print_menu():
    print("\n=== YouTube Music Fetcher (Threaded Mode) ===")
    print("1. Start download from enriched JSON (with threading)")
    print("2. Start download from enriched JSON (no threading)")
    print("0. Exit")

def prompt_path(prompt, must_exist=False):
    while True:
        path = input(f"{prompt.strip()} ").strip()
        logger.debug(f"User entered path: '{path}'")
        
        if not path:
            print(" Path cannot be empty.")
            continue
            
        if must_exist and not os.path.exists(path):
            logger.error(f"Path does not exist: {path}")
            print(" Path does not exist.")
            continue
            
        logger.debug(f"Path validated: {path}")
        return path

def prompt_thread_count():
    """Ask user for number of threads to use"""
    while True:
        try:
            count = input("Number of concurrent downloads (1-8, default 3): ").strip()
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
    epilog = COMMON_EPILOGS["downloader"].format(script="yt_FetchMK1.py")
    parser = create_standard_parser(
        description='Download audio files from enriched YouTube Music data',
        epilog=epilog
    )
    
    # Add common arguments (input, output, threads, quiet)
    add_common_arguments(parser, script_type="io")
    
    # Add script-specific arguments
    parser.add_argument('--artwork-dir', type=str,
                        help='Temporary artwork directory (default: same as output)')
    
    return parser.parse_args()

def run_cli_mode(args):
    """Run in CLI mode with provided arguments"""
    logger.info("CLI Mode Started")
    logger.debug(f"Input: {args.input}")
    logger.debug(f"Output: {args.output}")
    logger.debug(f"Threads: {args.threads}")
    
    # Validate input file
    is_valid, input_path, error = validate_input_file(args.input, extensions=['.json'])
    if not is_valid:
        logger.error(f"Invalid input file: {error}")
        return False
    
    logger.debug(f"Validated input file: {input_path}")
    
    # Validate and set up directories
    is_valid, output_dir, error = validate_directory(args.output, create=True)
    if not is_valid:
        logger.error(f"Invalid output directory: {error}")
        return False
    
    if args.artwork_dir:
        is_valid, artwork_dir, error = validate_directory(args.artwork_dir, create=True)
        if not is_valid:
            logger.error(f"Invalid artwork directory: {error}")
            return False
    else:
        artwork_dir = output_dir
    
    logger.debug(f"Validated directories - Output: {output_dir}, Artwork: {artwork_dir}")
    
    # Load data
    entries = load_enriched_json(str(input_path))
    if not entries:
        logger.error("No entries loaded from JSON file")
        return False
    
    # Validate thread count
    thread_count = args.threads
    is_valid, error = validate_thread_count(thread_count, max_threads=8)
    if not is_valid:
        logger.error(error)
        return False
    
    logger.info(f"Processing {len(entries)} tracks...")
    
    # Process tracks
    start_time = time.time()
    
    if thread_count == 0:
        logger.info("Using sequential processing")
        results = process_songs_sequential(entries, str(output_dir), json_path=str(input_path))
    else:
        logger.info(f"Using threaded processing with {thread_count} workers")
        logger.info(f"JSON state tracking enabled: {str(input_path)}")
        results = process_songs_threaded(entries, str(output_dir), thread_count, json_path=str(input_path))
    
    end_time = time.time()
    duration = end_time - start_time
    
    # Print results
    print(f"\n=== Summary ===")
    print(f" Success: {results['success']}")
    print(f" Failed: {results['failed']}")
    print(f" Skipped: {results['skipped']}")
    if results['metadata_failed'] > 0:
        print(f" Metadata Failed: {results['metadata_failed']}")
    print(f" Time: {duration:.2f} seconds")
    
    logger.info(f"Processing completed in {duration:.2f}s - Success: {results['success']}, Failed: {results['failed']}, Skipped: {results['skipped']}")
    
    return results['success'] > 0 or results['skipped'] > 0  # Success if any files processed

def run_interactive_mode():
    """Run in interactive menu mode"""
    logger.debug("=== Interactive Mode Started ===")
    logger.debug(f"Python version: {sys.version}")
    logger.debug(f"Working directory: {os.getcwd()}")
    logger.debug(f"Script path: {__file__}")
    
    while True:
        print_menu()
        choice = input("Choose an option: ").strip()
        logger.debug(f"User choice: '{choice}'")

        if choice in ["1", "2"]:
            logger.debug("Starting download process")
            
            json_path = prompt_path("Enter path to enriched JSON:", must_exist=True)
            output_dir = prompt_path("Enter output directory for audio files:")
            artwork_tmp = prompt_path("Enter temporary artwork folder (can be same as output):")

            logger.debug(f"Paths configured - JSON: {json_path}, Output: {output_dir}, Artwork: {artwork_tmp}")

            logger.debug("Ensuring output directories exist")
            ensure_output_dir(output_dir)
            ensure_output_dir(artwork_tmp)
            logger.debug("Directories created/verified")

            entries = load_enriched_json(json_path)
            if not entries:
                logger.warning("No entries loaded, returning to menu")
                continue

            start_time = time.time()
            
            if choice == "1":  # Threaded
                thread_count = prompt_thread_count()
                logger.debug(f"Using {thread_count} threads")
                logger.info(f"JSON state tracking enabled: {json_path}")
                results = process_songs_threaded(entries, output_dir, thread_count, json_path=json_path)
            else:  # Sequential
                results = process_songs_sequential(entries, output_dir, json_path=json_path)

            end_time = time.time()
            duration = end_time - start_time
            
            logger.debug(f"All processing complete in {duration:.2f} seconds")
            print(f"\n=== Summary ===")
            print(f" Success: {results['success']}")
            print(f" Failed: {results['failed']}")
            print(f" Skipped: {results['skipped']}")
            if results['metadata_failed'] > 0:
                print(f" Metadata Failed: {results['metadata_failed']}")
            print(f" Time: {duration:.2f} seconds")

        elif choice == "0":
            logger.debug("User chose to exit")
            print(" Goodbye!")
            break
        else:
            logger.debug(f"Invalid choice: {choice}")
            print(" Invalid option. Try again.")

def main():
    global logger
    args = parse_arguments()
    
    # Initialize logger with configurable debug level
    from spotyt.log import setup_logging, LoggerAdapter
    log_level = "DEBUG" if args.debug else "INFO"
    setup_logging("yt_fetch", level=log_level, quiet=args.quiet)
    logger = LoggerAdapter("yt_fetch")
    
    logger.info("YouTube Music Fetcher started")
    logger.debug(f"Arguments: {vars(args)}")
    
    try:
        # Check if CLI arguments were provided
        if args.input and args.output:
            # CLI mode
            logger.info("Running in CLI mode")
            success = run_cli_mode(args)
            logger.info(f"CLI mode completed: {'success' if success else 'failure'}")
            sys.exit(0 if success else 1)
        else:
            # Interactive mode (if missing required args for CLI)
            if args.input or args.output or args.threads > 0:
                logger.error("For CLI mode, both --input and --output are required")
                print("ERROR: For CLI mode, both --input and --output are required")
                print("Run without arguments for interactive mode")
                sys.exit(1)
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
