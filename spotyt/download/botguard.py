"""Recognizes when YouTube blocks us. See pace.py for what happens then."""
import re

FORBIDDEN = "403"
REFUSALS = {  # what yt-dlp says when YouTube refuses us, and not only this video
    "bot check": re.compile(r"confirm you're not a bot|requiring a captcha", re.IGNORECASE),
    "too many requests": re.compile(r"rate-limited by youtube|http error 429", re.IGNORECASE),
    FORBIDDEN: re.compile(r"http error 403", re.IGNORECASE),  # can also be this video
}

def why_refused(stderr):
    """
    One of the REFUSALS, or None if it was something else.
    yt-dlp's advice about cookies doesn't count: private and age-restricted videos get it too
    """
    message = stderr.replace("\u2019", "'")  # YouTube writes a curly apostrophe
    return next((reason for reason, pattern in REFUSALS.items() if pattern.search(message)), None)
