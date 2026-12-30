"""What can go wrong in a step. The message is ready to show to the user. One failed song is not an error."""

class SpotytError(Exception):
    """All errors below"""

class LoginError(SpotytError):
    """Spotify or YouTube needs a (new) login, or its settings are missing"""

class FileError(SpotytError):
    """A file can't be read or written"""

class ToolMissing(SpotytError):
    """A program needed for downloads isn't installed"""

class SpotifyError(SpotytError):
    """A request to Spotify failed. status: HTTP status, or None if there was no usable answer"""
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status

class YouTubeError(SpotytError):
    """YouTube or YouTube Music refused a request or can't be reached"""

class QuotaExceeded(YouTubeError):
    """YouTube accepts nothing more today"""
