"""
Moves Spotify playlists to YouTube: export, search, download, push.

    from spotyt import Pipeline
    Pipeline().run("My Playlist")
"""

def __getattr__(name):
    """Loads these when they are first used, so that importing one part of the library stays quick"""
    if name == "Pipeline":
        from spotyt.pipeline import Pipeline
        return Pipeline
    if name in ("Export", "Search", "Download", "Tags", "Lyrics", "Sound", "Files"):
        from spotyt.settings import Download, Export, Files, Lyrics, Search, Sound, Tags
        return {"Export": Export, "Search": Search, "Download": Download, "Tags": Tags, "Lyrics": Lyrics, "Sound": Sound, "Files": Files}[name]
    if name == "CoverFinder":
        from spotyt.audio.covers import CoverFinder
        return CoverFinder
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
