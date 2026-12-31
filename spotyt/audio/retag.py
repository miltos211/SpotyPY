"""Gives songs that are already there the tags that new ones get. Changes only what differs, and can take it back."""
import os
from itertools import zip_longest
from threading import Event

from mutagen.id3 import ID3, TXXX, WOAR, Frames
from mutagen.mp3 import MP3

from spotyt.audio.files import COMPLETE, NO_COVER, assign_filenames, check_entry_file, edit_copy, save_tags
from spotyt.audio.tags import OUR_TAGS, song_frames
from spotyt.log import get_logger
from spotyt.settings import Tags
from spotyt.threads import as_finished, worker_pool

logger = get_logger("retag")

BLOCK = 1 << 20

# Values are lists of texts, so that they can be saved as JSON

def _name(key):
    return "WOAR" if key.startswith("WOAR") else key

def _texts_of(frames):
    """{name: values} of the tags that belong to us"""
    known = {_name(key): [frame.url] if key.startswith("WOAR") else [str(text) for text in frame.text]
             for key, frame in frames.items() if _name(key) in OUR_TAGS}
    return {name: values for name, values in known.items() if any(values)}

def _frame(name, values):
    if name == "WOAR":
        return WOAR(url=values[0])
    if name.startswith("TXXX:"):
        return TXXX(encoding=3, desc=name.removeprefix("TXXX:"), text=values)
    return Frames[name](encoding=3, text=values)

def _has_wrong_year(path):
    """Earlier versions wrote it into a field that these tags don't have, so many players don't find it"""
    tags = ID3(path, translate=False)
    return tags.version < (2, 4, 0) and "TDRC" in tags

def _differences(now, wanted, ours):
    """All are {name: values}. ours: what other settings write. A tag that isn't wanted only goes if it is one of those"""
    new = {name: (now.get(name, []), wanted[name]) for name in OUR_TAGS if name in wanted and now.get(name) != wanted[name]}
    gone = [name for name in now if name not in wanted and any(other.get(name) == now[name] for other in ours)]
    return new | {name: (now[name], []) for name in gone}

def find_changes(song, path, settings=Tags(), years=None, earlier=()):
    """
    Returns {tag: (values now, values it should have)}, without those that are fine. An empty list: no such tag.
    earlier: other settings the song may have been tagged with. A tag that isn't wanted is only removed if it is from one
    of them. Others are from the user or another program
    """
    track, now = song["spotify"], _texts_of(ID3(path))
    title = track.get("name") or "".join(now.get("TIT2", []))
    wanted = _texts_of(song_frames(track, title, settings, years))
    ours = [_texts_of(song_frames(track, title, other, years)) for other in earlier]
    changes = _differences(now, wanted, ours)
    if "TDRC" in wanted and "TDRC" not in changes and _has_wrong_year(path):
        changes["TDRC"] = now["TDRC"], wanted["TDRC"]
    return changes

def _music(path):
    """Yields everything between the tags at the start and at the end"""
    end = os.path.getsize(path)
    with open(path, "rb") as file:
        file.seek(max(end - 128, 0))
        end -= 128 if file.read(3) == b"TAG" else 0
        file.seek(ID3(path).size)
        while block := file.read(min(BLOCK, end - file.tell())):
            yield block

def write_changes(path, new):
    """new: {tag: values}. All other tags stay. Returns {"status": 200} or {"status": 400, "error"}"""
    def change(copy):
        tags = MP3(copy, ID3=ID3).tags
        for name, values in new.items():
            tags.delall(name)
            if values:
                tags.add(_frame(name, values))
        save_tags(tags, copy)
        if any(before != after for before, after in zip_longest(_music(path), _music(copy))):
            return {"status": 400, "error": "The sound would have changed"}
        return {"status": 200}
    try:
        return edit_copy(path, change)
    except Exception as e:
        logger.debug("Exception details:", exc_info=True)
        return {"status": 400, "error": f"{type(e).__name__}: {e}"}

def _for_each(work, songs, folder, threads, on_progress):
    """
    work(song, path) returns (result, changes). Songs sharing a file are handled once.
    Returns {result: how many}
    """
    counts, stop = {"changed": 0, "same": 0, "failed": 0, "missing": 0}, Event()
    files = {name: song for name, song in reversed(list(zip(assign_filenames(songs, folder), songs)))}

    def one(name, song):
        path = os.path.join(folder, f"{name}.mp3")
        if stop.is_set():
            return "missing", {}
        return work(song, path) if check_entry_file(path, song) in (COMPLETE, NO_COVER) else ("missing", {})

    with worker_pool(threads or 1, on_stop=stop.set) as executor:
        futures = {executor.submit(one, name, song): song for name, song in reversed(files.items())}
        for done, future in enumerate(as_finished(futures), 1):
            result, changes = future.result()
            counts[result] += 1
            if on_progress:
                on_progress(done, len(files), futures[future], result, changes)
    return counts

def retag_songs(songs, folder, settings=Tags(), years=None, earlier=(), threads=1, before_change=None, on_progress=None):
    """
    before_change(path, changes) is called before a song is changed, see find_changes(). None: only look, change nothing.
    on_progress(done, total, song, result, changes) is called after each song. result: one of the words below.
    Returns how many: {"changed", "same", "failed", "missing"}. missing: not downloaded
    """
    def work(song, path):
        try:
            changes = find_changes(song, path, settings, years, earlier)
        except Exception as e:
            logger.error(f"{os.path.basename(path)}: its tags can't be read: {e}")
            return "failed", {}
        if not changes or not before_change:
            return "changed" if changes else "same", changes
        before_change(path, changes)
        result = write_changes(path, {name: after for name, (_, after) in changes.items()})
        if result["status"] != 200:
            logger.error(f"{os.path.basename(path)}: {result['error']}")
            return "failed", {}
        return "changed", changes
    return _for_each(work, songs, folder, threads, on_progress)

def _take_back(path, changes):
    """Returns (result, the changes that were undone). Tags that were changed again since then stay as they are"""
    try:
        now = _texts_of(ID3(path))
    except Exception as e:
        logger.error(f"{os.path.basename(path)}: its tags can't be read: {e}")
        return "failed", {}
    old = {name: before for name, (before, after) in changes.items() if now.get(name, []) == after and before != after}
    if not old:
        return "same", {}
    result = write_changes(path, old)
    if result["status"] != 200:
        logger.error(f"{os.path.basename(path)}: {result['error']}")
        return "failed", {}
    return "changed", {name: changes[name] for name in old}

def undo_songs(songs, folder, changes, threads=1, on_progress=None):
    """changes: {file name: its changes}, as before_change got them. on_progress and the result are those of retag_songs()"""
    def work(song, path):
        noted = changes.get(os.path.basename(path))
        return _take_back(path, noted) if noted else ("same", {})
    return _for_each(work, songs, folder, threads, on_progress)
