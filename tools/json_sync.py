#!/usr/bin/env python3
"""
JSON-MP3 Sync Utility for SpotifyToYT

This utility synchronizes enriched JSON files with actual MP3 files in the songs directory.
It updates download_state fields to reflect reality, enabling smart resume functionality.

Features:
- Scans songs directory for existing MP3 files
- Compares with enriched JSON download states
- Updates JSON to mark missing files as "pending" for re-download
- Validates existing files (size, accessibility)
- Creates backup of original JSON before modifications
- Provides detailed sync report

Usage:
    python tools/json_sync.py
"""

import os
import sys
import time
import uuid
from contextlib import nullcontext
from pathlib import Path
import shutil
from typing import Dict

# Use the downloader's own filename and file checks
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from spotyt.audio.files import assign_filenames, check_song_file, is_own_download, COMPLETE, DAMAGED, NO_COVER
from spotyt.locks import locked
from spotyt.store import get_download_state, load_tracks, save_tracks
from spotyt.system import allow_all_letters

def sync_json_with_mp3s(json_path: str, songs_dir: str, dry_run: bool = False) -> Dict[str, int]:
    """
    Synchronize enriched JSON with actual MP3 files. No download can run meanwhile. Raises FileError
    
    Returns dict with counts: {found, missing, corrupted, updated}
    """
    songs = locked(Path(songs_dir) / "download") if os.path.isdir(songs_dir) else nullcontext()
    with locked(json_path), songs:
        data = load_tracks(json_path)
        stats = {'found': 0, 'missing': 0, 'corrupted': 0, 'updated': 0, 'already_pending': 0}
        print(f"\nAnalyzing {len(data)} tracks...")
        for i, (entry, filename) in enumerate(zip(data, assign_filenames(data, songs_dir)), 1):
            spotify = entry.get('spotify') or {}
            song = f"{spotify.get('name', 'Unknown')} by {', '.join(spotify.get('artists') or ['Unknown'])}"
            message = _sync_entry(entry, os.path.join(songs_dir, f"{filename}.mp3"), stats)
            if message:
                print(f"[{i}/{len(data)}] {message}: {song}")

        if not dry_run and stats['updated'] > 0:
            backup_path = f"{json_path}.backup.{int(time.time())}.{uuid.uuid4().hex[:8]}"
            shutil.copy2(json_path, backup_path)
            print(f"\nCreated backup: {backup_path}")
            save_tracks(data, json_path)
            print(f"Updated JSON saved: {json_path}")
    return stats

def _sync_entry(entry, file_path, stats):
    """Changes the download state of one song, and counts it. Returns what to show, or None"""
    download_state = get_download_state(entry)
    file_status = check_song_file(file_path, entry.get('spotify') or {})

    # Untagged files only count if the download is known to have finished
    if file_status in (COMPLETE, NO_COVER) or is_own_download(file_path, entry):
        stats['found'] += 1
        if download_state['status'] == 'completed':
            return None
        download_state.update(status='completed', file_path=file_path, file_size=os.path.getsize(file_path),
                              completed_at=time.strftime('%Y-%m-%d %H:%M:%S'))
        stats['updated'] += 1
        return "Found"

    if file_status == DAMAGED:
        stats['corrupted'] += 1
        message, error = "Unusable (will re-download)", 'File corrupted or incomplete - needs re-download'
    else:
        stats['missing'] += 1
        if download_state['status'] == 'pending':
            stats['already_pending'] += 1
            return "Already pending"
        message, error = "Missing (will download)", 'File missing - needs download'
    download_state.update(status='pending', last_error=error)
    if file_status != DAMAGED:
        download_state['file_path'] = None
    stats['updated'] += 1
    return message

def print_report(stats: Dict[str, int], dry_run: bool = False):
    """Print sync report"""
    print(f"\n{'=' * 50}")
    print(f"SYNC REPORT {'(DRY RUN)' if dry_run else ''}")
    print(f"{'=' * 50}")
    print(f"Files found and valid:     {stats.get('found', 0)}")
    print(f"Files missing:             {stats.get('missing', 0)}")
    print(f"Files corrupted:           {stats.get('corrupted', 0)}")  
    print(f"Already pending:           {stats.get('already_pending', 0)}")
    print(f"JSON entries updated:      {stats.get('updated', 0)}")
    
    total_issues = stats.get('missing', 0) + stats.get('corrupted', 0)
    if total_issues > 0:
        print(f"\n🎯 {total_issues} tracks will be downloaded on next run")
    else:
        print(f"\n✨ All tracks are properly downloaded!")

def main():
    allow_all_letters()
    print("SpotifyToYT JSON-MP3 Sync Utility")
    print("=" * 40)
    
    # Get input paths
    json_path = input("Enter path to enriched JSON file: ").strip()
    if not json_path:
        print("JSON path is required")
        return
    
    if not os.path.exists(json_path):
        print(f"JSON file not found: {json_path}")
        return
    
    songs_dir = input("Enter path to this playlist's songs folder (default: songs/): ").strip()
    if not songs_dir:
        songs_dir = "songs/"
    
    # Ask for dry run
    dry_run_input = input("🧪 Dry run? (y/N): ").strip().lower()
    dry_run = dry_run_input in ['y', 'yes']
    
    if dry_run:
        print("\n🧪 DRY RUN MODE - No files will be modified")
    else:
        print("\nLIVE MODE - JSON will be updated and backup created")
        confirm = input("Continue? (y/N): ").strip().lower()
        if confirm not in ['y', 'yes']:
            print("Cancelled")
            return
    
    # Perform sync
    try:
        stats = sync_json_with_mp3s(json_path, songs_dir, dry_run)
        print_report(stats, dry_run)
        
        if not dry_run and stats.get('updated', 0) > 0:
            print(f"\n🚀 Ready for resume! Choose 'Continue an earlier run' in `spotyt` to download the missing tracks.")
            
    except Exception as e:
        print(f"\nError during sync: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()