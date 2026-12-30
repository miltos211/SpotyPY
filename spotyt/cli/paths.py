"""
Centralized path handling utilities for spotifyToYT project.
Provides consistent, robust path operations across all scripts.
"""
import os
import sys
from pathlib import Path
from typing import Union, Optional

def resolve_path(path_input: Union[str, Path], must_exist: bool = False, 
                create_parent: bool = False) -> Optional[Path]:
    """
    Resolve and validate a path with comprehensive error handling.
    
    Args:
        path_input: String or Path object to resolve
        must_exist: If True, path must exist or returns None
        create_parent: If True, create parent directories if they don't exist
    
    Returns:
        Resolved Path object or None if invalid/doesn't exist
    """
    if not path_input:
        return None
    
    try:
        # Convert to Path and resolve (handles ~, .., relative paths)
        path = Path(path_input).expanduser().resolve()
        
        # Check existence if required
        if must_exist and not path.exists():
            return None
        
        # Create parent directories if requested
        if create_parent and not path.parent.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
        
        return path
        
    except (OSError, ValueError, RuntimeError) as e:
        # Handle invalid paths, permission errors, etc.
        return None

def validate_input_file(path_input: Union[str, Path], extensions: list = None) -> tuple[bool, Optional[Path], str]:
    """
    Validate an input file path.
    
    Args:
        path_input: File path to validate
        extensions: List of allowed extensions (e.g., ['.json', '.txt'])
    
    Returns:
        (is_valid, resolved_path, error_message)
    """
    if not path_input:
        return False, None, "Path cannot be empty"
    
    path = resolve_path(path_input, must_exist=True)
    if not path:
        return False, None, f"File not found: {path_input}"
    
    if not path.is_file():
        return False, None, f"Path is not a file: {path}"
    
    if extensions:
        if path.suffix.lower() not in [ext.lower() for ext in extensions]:
            return False, None, f"File must have one of these extensions: {extensions}"
    
    # Check if file is readable
    try:
        with path.open('r', encoding='utf-8') as f:
            f.read(1)  # Try to read one character
    except (PermissionError, UnicodeDecodeError, OSError) as e:
        return False, None, f"Cannot read file: {e}"
    
    return True, path, ""

def validate_output_file(path_input: Union[str, Path], create_parent: bool = True) -> tuple[bool, Optional[Path], str]:
    """
    Validate an output file path.
    
    Args:
        path_input: Output file path to validate
        create_parent: If True, create parent directories
    
    Returns:
        (is_valid, resolved_path, error_message)
    """
    if not path_input:
        return False, None, "Output path cannot be empty"
    
    path = resolve_path(path_input, create_parent=create_parent)
    if not path:
        return False, None, f"Invalid output path: {path_input}"
    
    # Check if parent directory exists or can be created
    if not path.parent.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except (PermissionError, OSError) as e:
            return False, None, f"Cannot create output directory: {e}"
    
    # Check if we can write to the directory
    try:
        # Try creating a temporary file in the directory
        temp_file = path.parent / f".test_write_{os.getpid()}"
        temp_file.touch()
        temp_file.unlink()
    except (PermissionError, OSError) as e:
        return False, None, f"Cannot write to output directory: {e}"
    
    # Warn if file exists (but don't fail)
    if path.exists():
        # This is just a warning, not an error
        pass
    
    return True, path, ""

def validate_directory(path_input: Union[str, Path], create: bool = True, 
                      must_exist: bool = False) -> tuple[bool, Optional[Path], str]:
    """
    Validate a directory path.
    
    Args:
        path_input: Directory path to validate
        create: If True, create directory if it doesn't exist
        must_exist: If True, directory must already exist
    
    Returns:
        (is_valid, resolved_path, error_message)
    """
    if not path_input:
        return False, None, "Directory path cannot be empty"
    
    path = resolve_path(path_input)
    if not path:
        return False, None, f"Invalid directory path: {path_input}"
    
    # Check existence
    if path.exists():
        if not path.is_dir():
            return False, None, f"Path exists but is not a directory: {path}"
    else:
        if must_exist:
            return False, None, f"Directory does not exist: {path}"
        
        if create:
            try:
                path.mkdir(parents=True, exist_ok=True)
            except (PermissionError, OSError) as e:
                return False, None, f"Cannot create directory: {e}"
    
    # Check if directory is writable
    try:
        temp_file = path / f".test_write_{os.getpid()}"
        temp_file.touch()
        temp_file.unlink()
    except (PermissionError, OSError) as e:
        return False, None, f"Directory is not writable: {e}"
    
    return True, path, ""
