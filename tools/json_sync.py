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

import json
import os
import sys
import time
from pathlib import Path
import shutil
from typing import Dict, List, Tuple, Optional

# Use the downloader's own filename and file checks
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from spotyt.audio.files import assign_filenames, check_song_file, is_own_download, COMPLETE, NO_COVER

def sync_json_with_mp3s(json_path: str, songs_dir: str, dry_run: bool = False) -> Dict[str, int]:
    """
    Synchronize enriched JSON with actual MP3 files
    
    Returns dict with counts: {found, missing, corrupted, updated}
    """
    # Load JSON
    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        raise ValueError(f"Failed to load JSON: {e}") from e
    
    filenames = assign_filenames(data, songs_dir)
    
    stats = {
        'found': 0,
        'missing': 0, 
        'corrupted': 0,
        'updated': 0,
        'already_pending': 0
    }
    
    print(f"\nAnalyzing {len(data)} tracks...")
    
    for i, entry in enumerate(data):
        spotify = entry.get('spotify', {})
        song_name = spotify.get('name', 'Unknown')
        artists = ', '.join(spotify.get('artists', ['Unknown']))
        
        # Initialize download_state if missing
        if 'download_state' not in entry:
            entry['download_state'] = {
                "status": "pending",
                "attempt_count": 0,
                "failure_count": 0,
                "last_error": None,
                "last_attempt": None,
                "delays_applied": [],
                "file_path": None,
                "file_size": None,
                "completed_at": None
            }
        
        download_state = entry['download_state']
        current_status = download_state.get('status', 'pending')
        current_path = download_state.get('file_path')
        
        # Untagged files only count if the download is known to have finished
        found_file = os.path.join(songs_dir, f"{filenames[i]}.mp3")
        file_status = check_song_file(found_file, spotify)
        
        if file_status in (COMPLETE, NO_COVER) or is_own_download(entry, songs_dir, filenames[i]):
            # File exists and is valid
            stats['found'] += 1
            
            if current_status != 'completed':
                # Update JSON to reflect completed status
                download_state['status'] = 'completed'
                download_state['file_path'] = found_file
                download_state['file_size'] = os.path.getsize(found_file)
                download_state['completed_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
                stats['updated'] += 1
                print(f"[{i+1}/{len(data)}] Found: {song_name} by {artists}")
            
        elif os.path.exists(found_file):
            # Corrupted, partial, or a different song
            stats['corrupted'] += 1
            download_state['status'] = 'pending'
            download_state['file_path'] = None
            download_state['last_error'] = 'File corrupted, incomplete or a different song - needs re-download'
            stats['updated'] += 1
            print(f"[{i+1}/{len(data)}] Unusable (will re-download): {song_name} by {artists}")
            
        else:
            # File is missing
            stats['missing'] += 1
            
            if current_status == 'pending':
                stats['already_pending'] += 1
                print(f"[{i+1}/{len(data)}] Already pending: {song_name} by {artists}")
            else:
                # Mark as pending for re-download
                download_state['status'] = 'pending'
                download_state['file_path'] = None
                download_state['last_error'] = 'File missing - needs download'
                stats['updated'] += 1
                print(f"[{i+1}/{len(data)}] Missing (will download): {song_name} by {artists}")
    
    # Save updated JSON (unless dry run)
    if not dry_run and stats['updated'] > 0:
        # Create backup first
        backup_path = f"{json_path}.backup.{int(time.time())}"
        shutil.copy2(json_path, backup_path)
        print(f"\nCreated backup: {backup_path}")
        
        # Save updated JSON
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"Updated JSON saved: {json_path}")
    
    return stats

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