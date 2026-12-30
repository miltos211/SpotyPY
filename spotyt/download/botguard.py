"""Recognizes YouTube's bot check and decides how long to wait after it."""
import random

from spotyt.log import get_logger

logger = get_logger("download")

def detect_youtube_bot_blocking(stderr_output):
    """
    Detect YouTube's 'Sign in to confirm you're not a bot' error
    
    Args:
        stderr_output: yt-dlp stderr string
        
    Returns:
        bool: True if bot detection pattern found
    """
    blocking_patterns = [
        "sign in to confirm you're not a bot",
        "use --cookies-from-browser or --cookies",
        "authentication. see"  # Part of the full error message
    ]
    
    stderr_lower = stderr_output.lower()
    return any(pattern in stderr_lower for pattern in blocking_patterns)

def calculate_smart_bot_delay(thread_count=1, recent_failure_count=0, recent_attempt_count=0, song_failures=0, song_attempts=0):
    """
    Calculate optimal delay for bot detection recovery
    
    Formula:
    - Base: 80 seconds (conservative starting point)
    - Thread Factor: +40% per extra thread (reduces suspicion on single-threaded downloads)
    - Failure Rate Factor: Double delay at 100% batch failure rate (linear scaling)
    - Song Penalty: +50% max for problem tracks (tracks that consistently fail)
    - Randomization: ±20% variance to break predictable patterns
    - Range: 60-240 seconds (user-specified acceptable range)
    
    Args:
        thread_count: Number of concurrent download threads
        recent_failure_count: Recent failures in batch
        recent_attempt_count: Recent attempts in batch  
        song_failures: Individual song failure count
        song_attempts: Individual song attempt count
        
    Returns:
        float: Delay in seconds (60-240 range)
    """
    base_delay = 80
    
    # Thread escalation: +40% per extra thread
    thread_factor = 1 + (thread_count - 1) * 0.4
    
    # Batch failure rate escalation: double at 100% failure rate  
    if recent_attempt_count > 0:
        batch_failure_rate = recent_failure_count / recent_attempt_count
        failure_factor = 1 + batch_failure_rate
    else:
        failure_factor = 1
    
    # Individual song penalty for problem tracks
    if song_attempts > 0:
        song_failure_rate = song_failures / song_attempts
        song_penalty = 1 + (song_failure_rate * 0.5)  # +50% max penalty
    else:
        song_penalty = 1
    
    # Calculate with all factors
    calculated = base_delay * thread_factor * failure_factor * song_penalty
    
    # Randomize (±20% variance)  
    randomized = random.uniform(calculated * 0.8, calculated * 1.2)
    
    # Clamp to acceptable range
    final_delay = max(60, min(240, randomized))
    
    logger.debug(f"Smart delay calculation: base={base_delay}, thread_factor={thread_factor:.2f}, failure_factor={failure_factor:.2f}, song_penalty={song_penalty:.2f}, final={final_delay:.1f}s")
    
    return final_delay
