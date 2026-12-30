"""
Logging for the library and for the scripts that use it.

Library files only ask for a logger with get_logger(). The running script calls
setup_logging(), which sets the level, the console and the log file for all of them.
Until then nothing is printed and no file is created.
"""
import logging
import sys
import threading
from pathlib import Path

# Thread-safe print lock for legacy compatibility
print_lock = threading.Lock()

# Every logger of the project is a child of this one and follows its settings
ROOT_NAME = "spotyt"
logging.getLogger(ROOT_NAME).addHandler(logging.NullHandler())

class ThreadSafeFormatter(logging.Formatter):
    """Adds the thread ID, and the logger's name without the shared "spotyt." in front"""

    def format(self, record):
        if threading.current_thread() != threading.main_thread():
            thread_id = threading.get_ident() % 1000  # Short thread ID
            record.thread_id = f"T{thread_id}"
        else:
            record.thread_id = "MAIN"
        record.part = record.name.removeprefix(f"{ROOT_NAME}.")

        return super().format(record)

def reset_logging():
    """Back to the state before setup_logging(): no console, no file"""
    root = logging.getLogger(ROOT_NAME)
    for handler in root.handlers[:]:
        root.removeHandler(handler)
        handler.close()
    root.addHandler(logging.NullHandler())
    root.setLevel(logging.NOTSET)
    root.propagate = True

def setup_logging(script_name: str, level: str = "INFO", quiet: bool = False):
    """
    Setup logging for a script and for all library code it uses.

    Args:
        script_name: Name of the script (e.g., "spoty_exporter"). Messages go to logs/<script_name>.log
        level: Logging level ("DEBUG", "INFO", "WARNING", "ERROR")
        quiet: If True, only log WARNING and above to console

    Returns:
        logger: The script's own logger
    """
    reset_logging()  # Avoids duplicate messages when called again

    log_level = getattr(logging, level.upper())
    root = logging.getLogger(ROOT_NAME)
    root.setLevel(log_level)
    root.propagate = False

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.WARNING if quiet else log_level)
    console_handler.setFormatter(ThreadSafeFormatter(fmt='[%(levelname)s] %(message)s'))
    root.addHandler(console_handler)

    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    file_handler = logging.FileHandler(log_dir / f"{script_name}.log", encoding='utf-8')
    file_handler.setFormatter(ThreadSafeFormatter(
        fmt='[%(asctime)s] [%(levelname)s] [%(thread_id)s] %(part)s: %(message)s',
        datefmt='%H:%M:%S'
    ))
    root.addHandler(file_handler)

    return get_logger(script_name)

def get_logger(name: str = None) -> logging.Logger:
    """
    Get a logger that follows the settings of the running script.

    Args:
        name: Shown in the log file. If None, uses the calling module name
    """
    if name is None:
        # Try to determine caller's module name
        frame = sys._getframe(1)
        name = Path(frame.f_globals.get('__file__', 'unknown')).stem

    return logging.getLogger(f"{ROOT_NAME}.{name}")

def thread_safe_print(message: str):
    """
    Thread-safe print function for legacy compatibility.
    Use logger.info() instead when possible.
    """
    with print_lock:
        print(message)

class LoggerAdapter:
    """
    Adapter to make transitioning from print/debug_log easier.
    Provides familiar method names while using proper logging.
    """
    
    def __init__(self, logger_name: str):
        self.logger = get_logger(logger_name)
    
    def info(self, message: str, **kwargs):
        """Log info message"""
        self.logger.info(message, **kwargs)
    
    def debug(self, message: str, **kwargs):
        """Log debug message"""
        self.logger.debug(message, **kwargs)
    
    def warning(self, message: str, **kwargs):
        """Log warning message"""
        self.logger.warning(message, **kwargs)
    
    def error(self, message: str, **kwargs):
        """Log error message"""
        self.logger.error(message, **kwargs)
    
    def exception(self, message: str, **kwargs):
        """Log error message with the current exception's stack trace"""
        self.logger.exception(message, **kwargs)
    
    def success(self, message: str):
        """Log success message (as info with prefix)"""
        self.logger.info(f"✓ {message}")
    
    def progress(self, current: int, total: int, message: str = ""):
        """Log progress message"""
        if message:
            self.logger.info(f"[{current}/{total}] {message}")
        else:
            self.logger.info(f"Progress: {current}/{total}")
    
    # Legacy compatibility methods
    def debug_log(self, message: str, level: str = "INFO"):
        """Legacy compatibility for debug_log function"""
        level_map = {
            "INFO": self.info,
            "DEBUG": self.debug,
            "WARNING": self.warning,
            "ERROR": self.error,
            "WARN": self.warning
        }
        log_func = level_map.get(level.upper(), self.info)
        log_func(message)

# Example usage functions for easy migration
def create_logger(script_name: str, quiet: bool = False) -> LoggerAdapter:
    """
    Create a logger adapter for easy migration from print statements.
    
    Args:
        script_name: Name of the script
        quiet: If True, suppress verbose console output
    
    Returns:
        LoggerAdapter: Easy-to-use logger adapter
    """
    setup_logging(script_name, quiet=quiet)
    return LoggerAdapter(script_name)
