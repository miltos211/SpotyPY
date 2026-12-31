"""All songs of a playlist: threaded or one by one, saving progress after each."""
import os
import threading
from collections import Counter
from functools import partial

from spotyt.audio.covers import CoverFinder
from spotyt.audio.filenames import USUAL
from spotyt.audio.files import remove_leftovers
from spotyt.audio.lrclib import LyricsFinder
from spotyt.audio.lyrics import FAILED, LyricsWriter
from spotyt.audio.originals import find_duplicates, names_by_album, with_original_albums
from spotyt.audio.sound import SoundEditor
from spotyt.audio.versions import earliest_years
from spotyt.config import DEFAULT_THREADS
from spotyt.download.pace import Pace
from spotyt.download.report import Report
from spotyt.download.worker import add_tags_and_artwork, download_song, get_song_names, get_video_id
from spotyt.errors import FileError, SpotytError
from spotyt.log import get_logger
from spotyt.settings import Download, Sound, Tags
from spotyt.store import SongTexts, get_download_state, save_tracks, should_skip_problem_song
from spotyt.threads import as_finished, worker_pool

logger = get_logger("download")

def create_shared_context(entries, output_dir=None, settings=Download(), tags=Tags(), lyrics=None, sound=None,
                          patterns=(USUAL,)):
    """State shared by all download workers. patterns: for the names of the files, see assign_filenames()"""
    if output_dir:
        remove_leftovers(output_dir)
    sound = sound or SoundEditor(Sound(volume="off"), settings.quality, None, None)
    sound.warn()
    filenames = names_by_album(entries, output_dir, patterns, tags.original_album, _can_download)
    for entry in entries:
        get_download_state(entry)
    cancelled = threading.Event()
    return {
        'settings': settings,
        'tagging': {'settings': tags, 'years': earliest_years(entries) if tags.earliest_year else None},
        'lyrics': LyricsWriter(LyricsFinder(lyrics, patient=False)) if lyrics and lyrics.lyrics != "off" else None,
        'sound': sound,
        'report': Report(),
        'pace': Pace(settings, cancelled),
        'filenames': filenames,
        'file_locks': {name: threading.Lock() for name in filenames},
        'finished_files': set(),
        'duplicates': find_duplicates(entries, filenames, output_dir, _can_download) if settings.duplicates == "skip" else {},
        'songs': _songs_to_tag(entries, filenames, output_dir, tags),
        'cancelled': cancelled
    }

def _songs_to_tag(entries, filenames, output_dir, tags):
    """{file name: the song as it is written into it}. The entries themselves are what is saved"""
    songs = with_original_albums(entries, filenames, output_dir, tags.original_album, _can_download)
    return {name: song for name, song in reversed(list(zip(filenames, songs)))}

def _can_download(entry):
    return bool(get_video_id(entry)) and not should_skip_problem_song(get_download_state(entry))

def download_threaded(entries, output_dir, max_workers=DEFAULT_THREADS, json_path=None, on_progress=None, covers=None,
                      settings=Download(), tags=Tags(), lyrics=None, sound=None, patterns=(USUAL,)):
    """Download several songs at the same time. tags: how they are tagged. lyrics: a Lyrics, sound: a SoundEditor, or None for none. patterns: see assign_filenames(). See _finish_all() for on_progress, covers and the result"""
    shared_context = create_shared_context(entries, output_dir, settings, tags, lyrics, sound, patterns)
    _log_songs(entries)
    total = len(entries)

    def stop():
        shared_context['cancelled'].set()
        logger.warning("Stopping downloads and saving progress")
        _save_progress(entries, json_path)

    logger.info(f"Processing {total} songs with {max_workers} concurrent download threads...")
    try:
        with worker_pool(max_workers, on_stop=stop) as executor:
            futures = {executor.submit(download_song, (index, entry, total, output_dir, shared_context)): index
                       for index, entry in enumerate(entries, 1)}
            finished = ((futures[future], future.result) for future in as_finished(futures))
            return _finish_all(finished, entries, json_path, on_progress, covers, shared_context)
    except BaseException:
        _save_progress(entries, json_path)  # Include downloads that were still finishing
        raise
    finally:
        shared_context['report'].log(shared_context['pace'].paused_seconds())

def download_sequential(entries, output_dir, json_path=None, on_progress=None, covers=None, settings=Download(), tags=Tags(),
                        lyrics=None, sound=None, patterns=(USUAL,)):
    """Download the songs one by one. See _finish_all() for on_progress, covers and the result"""
    shared_context = create_shared_context(entries, output_dir, settings, tags, lyrics, sound, patterns)
    _log_songs(entries)
    total = len(entries)
    logger.info(f"Downloading {total} tracks sequentially...")
    finished = ((index, partial(download_song, (index, entry, total, output_dir, shared_context)))
                for index, entry in enumerate(entries, 1))
    try:
        return _finish_all(finished, entries, json_path, on_progress, covers, shared_context)
    except BaseException:
        _save_progress(entries, json_path)
        raise
    finally:
        shared_context['report'].log(shared_context['pace'].paused_seconds())

def _finish_all(finished, entries, json_path, on_progress, covers, shared_context):
    """
    Adds the tags and artwork of each download, and saves the progress. finished: yields (index, get_result).
    on_progress(done, total, entry, result) is called when nothing is left to do for a song. result: one of the words below.
    covers: a CoverFinder with other sizes or sources.
    Returns how many songs ended in each way. "skipped": already there. "unavailable": no video, or it failed too often.
    "metadata_failed": downloaded, but the tags or artwork are missing
    """
    covers, texts, without_lyrics = covers or CoverFinder(), SongTexts(), 0
    results = {"success": 0, "failed": 0, "skipped": 0, "unavailable": 0, "metadata_failed": 0}
    for done, (index, get_result) in enumerate(finished, 1):
        result = _get_result(get_result, index, entries)
        if isinstance(result, dict):
            path = result["file_path"]
            result = _add_metadata(index, len(entries), result, covers, shared_context['tagging'])
            without_lyrics += not _add_lyrics(entries[index - 1], path, shared_context['lyrics'])
        elif result not in results:
            result = "failed"
        results[result] += 1
        if result not in ("skipped", "unavailable"):
            _save_progress(entries, json_path, texts)
        if on_progress:
            on_progress(done, len(entries), entries[index - 1], result)
    if json_path:
        _save_final_state(entries, json_path)
    if without_lyrics:
        logger.warning(f"LRCLIB didn't answer for {without_lyrics} songs, so they have no lyrics yet. To get them: spotyt lyrics")
    return results

def _log_songs(entries):
    for index, entry in enumerate(entries, 1):
        title, artists = get_song_names(entry)
        state = entry['download_state']
        logger.debug(f"Song #{index}: '{title}' by {artists} | Status: {state['status']} ({state['failure_count']}/{state['attempt_count']} failures)")

def _get_result(get_result, index, entries):
    """The result of download_song. A crash counts as a failed song, so the others continue. A SpotytError stops all"""
    total = len(entries)
    try:
        result = get_result()
    except SpotytError:
        raise
    except Exception as e:
        logger.error(f"=== DOWNLOAD EXCEPTION === Song #{index}: '{get_song_names(entries[index - 1])[0]}' | Error: {e}")
        logger.debug("Exception details:", exc_info=True)
        logger.error(f"✗ [{index}/{total}] Download exception: {str(e)}")
        return "failed"

    if isinstance(result, dict):
        logger.info(f"✓ [{index}/{total}] Downloaded: {os.path.basename(result['file_path'])}")
    elif result == "skipped":
        logger.info(f"✓ [{index}/{total}] Already there")
    elif result == "unavailable":
        logger.warning(f"⚠ [{index}/{total}] No usable video")
    else:
        logger.debug(f"Song #{index}: {result}")
        logger.warning(f"✗ [{index}/{total}] Download failed")
    return result

def _add_metadata(index, total, song, covers, tagging):
    """Returns "success" or "metadata_failed" """
    name = os.path.basename(song["file_path"])
    logger.info(f"[{index}/{total}] Processing metadata: {name}")
    try:
        if add_tags_and_artwork(song["file_path"], song["entry"], covers, tagging) == "success":
            logger.info(f"✓ [{index}/{total}] Complete: {name}")
            return "success"
        logger.warning(f"⚠ [{index}/{total}] Downloaded but metadata failed")
    except Exception as e:
        logger.error(f"=== METADATA EXCEPTION === Song #{index}: '{get_song_names(song['entry'])[0]}' | Error: {e}")
        logger.debug("Exception details:", exc_info=True)
        logger.error(f"⚠ [{index}/{total}] Metadata exception: {str(e)}")
    return "metadata_failed"

def _add_lyrics(entry, path, writer):
    """Returns False if it isn't known if there are any. That is no problem of the download"""
    return not writer or writer.add(entry, path) != FAILED

def _save_progress(entries, json_path, texts=None):
    """If it fails, the downloads continue. texts: a SongTexts, to be faster"""
    if json_path:
        try:
            save_tracks(entries, json_path, texts)
        except FileError as e:
            logger.error(str(e))

def _save_final_state(entries, json_path):
    """Raises FileError: without this file, the next run doesn't know what happened"""
    save_tracks(entries, json_path)
    logger.info(f"Final JSON state saved: {len(entries)} entries")
    count = Counter(entry['download_state']['status'] for entry in entries)
    logger.info(f"JSON state summary - Completed: {count['completed']}, Failed: {count['failed']}, Skipped: {count['skipped']}")
