"""
Moves Spotify playlists to YouTube: export, search, download, push.

    from spotyt import Pipeline
    Pipeline().run("My Playlist")
"""

def __getattr__(name):
    """Loads Pipeline when it is first used, so that importing one part of the library stays quick"""
    if name == "Pipeline":
        from spotyt.pipeline import Pipeline
        return Pipeline
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
