"""
Shared CLI utilities for spotifyToYT project.
Reduces code duplication across scripts.
"""
import argparse

from spotyt.config import MAX_THREADS
from spotyt.errors import SpotytError

def add_common_arguments(parser: argparse.ArgumentParser, script_type: str = "general"):
    """
    Add common CLI arguments that are shared across scripts.
    
    Args:
        parser: ArgumentParser instance to add arguments to
        script_type: Type of script ("input", "output", "io") to determine which args to add
    """
    
    if script_type in ["input", "io"]:
        parser.add_argument('-i', '--input', type=str,
                            help='Input file path')
    
    if script_type in ["output", "io"]:
        parser.add_argument('-o', '--output', type=str,
                            help='Output file/directory path')
    
    # Quiet flag for all scripts
    parser.add_argument('-q', '--quiet', action='store_true',
                        help='Suppress verbose output')
    
    # Debug flag for all scripts
    parser.add_argument('--debug', action='store_true',
                        help='Enable detailed debug logging (default: INFO level)')
    
    # Threading support for applicable scripts
    if script_type in ["threaded", "io"]:
        parser.add_argument('-t', '--threads', type=int, default=0,
                            help='Number of concurrent threads (0=sequential, default: 0)')

def describe_error(error: Exception) -> str:
    """The message to show when a command stops"""
    return str(error) if isinstance(error, SpotytError) else f"Unexpected error: {error}"

def validate_thread_count(thread_count: int, max_threads: int = MAX_THREADS) -> tuple[bool, str]:
    """
    Validate thread count argument.
    
    Args:
        thread_count: Number of threads requested
        max_threads: Maximum allowed threads
    
    Returns:
        (is_valid, error_message)
    """
    if thread_count < 0 or thread_count > max_threads:
        return False, f"Thread count must be between 0-{max_threads} (0 = sequential)"
    return True, ""

def create_standard_parser(description: str, epilog: str = None) -> argparse.ArgumentParser:
    """
    Create a standardized ArgumentParser with consistent formatting.
    
    Args:
        description: Description of the script
        epilog: Examples and additional help text
    
    Returns:
        Configured ArgumentParser
    """
    return argparse.ArgumentParser(
        description=description,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=epilog
    )

# Common argument patterns for easy reuse
COMMON_EPILOGS = {
    "exporter": '''
Examples:
  {script} -l                                 # List items
  {script} -p "Item Name" -o output.json     # Export by name
  {script} -p 1 -o output.json               # Export by index
''',
    
    "processor": '''
Examples:
  {script} -i input.json -o output.json      # Sequential processing  
  {script} -i input.json -t 5                # With 5 threads
  {script} -i input.json -t 3 -q             # Quiet mode
''',
    
    "downloader": '''
Examples:
  {script} -i input.json -o output_dir/      # Sequential download
  {script} -i input.json -o output_dir/ -t 5 # With 5 threads  
  {script} -i input.json -o output_dir/ -q   # Quiet mode
'''
}
