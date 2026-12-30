#!/bin/bash

# SpotifyToYT Pipeline Script: asks its questions, the work is done by the spotyt command
# Usage: ./start.sh [playlist_name_or_url_or_index] [--resume|--fresh] [--debug]
#    or: ./start.sh --liked-songs [--test-limit N] [--resume|--fresh] [--debug]
#
# --resume  reuse the last export and search, and only download what's missing
# --fresh   export and search again (songs already downloaded are still skipped)
# With neither, you are asked if an earlier run exists.

set -e  # Exit on any error

PLAYLIST=""
LIKED_SONGS=false
RESUME_MODE="ask"
LIMIT=()
DEBUG=()

while [[ $# -gt 0 ]]; do
    case $1 in
        --debug) DEBUG=(--debug) ;;
        --liked-songs) LIKED_SONGS=true ;;
        --resume) RESUME_MODE="resume" ;;
        --fresh) RESUME_MODE="fresh" ;;
        --test-limit) LIMIT=(--limit "$2"); shift ;;
        *) [[ -n "$PLAYLIST" ]] || PLAYLIST="$1" ;;
    esac
    shift
done

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

print_step() {
    echo -e "${BLUE}[$(date '+%H:%M:%S')] $1${NC}"
}

print_success() {
    echo -e "${GREEN}✓ $1${NC}"
}

print_error() {
    echo -e "${RED}✗ $1${NC}"
    exit 1
}

print_warning() {
    echo -e "${YELLOW}⚠ $1${NC}"
}

print_banner() {
    echo -e "$1"
    echo "=========================================="
    echo "$2"
    echo "=========================================="
    echo -e "${NC}"
}

spotyt() {
    python -m spotyt.cli.main "$@"
}

check_python() {
    if ! command -v python &> /dev/null; then
        print_error "Python is not installed or not in PATH"
    fi
    if ! python -c "import spotipy, ytmusicapi, yt_dlp, mutagen" &> /dev/null; then
        print_error "Required packages not installed. Run: pip install -r requirements.txt"
    fi
}

show_usage() {
    echo "Usage: $0 [playlist_name_or_url_or_index] [--resume|--fresh] [--debug]"
    echo "   or: $0 --liked-songs [--test-limit N] [--resume|--fresh] [--debug]"
    echo ""
    echo "Examples:"
    echo "  $0 \"My Awesome Playlist\"                   # Normal playlist operation"
    echo "  $0 \"My Awesome Playlist\" --resume          # Continue an earlier run"
    echo "  $0 \"https://open.spotify.com/playlist/...\" # Playlist by URL"
    echo "  $0 1 --debug                                # Playlist by index, with detailed messages"
    echo "  $0 --liked-songs                            # All liked songs"
    echo "  $0 --liked-songs --test-limit 5             # The 5 newest liked songs"
    echo ""
}

# Sets NAME (of the files) and EARLIER_SONGS (how many songs an earlier run has, empty if there is none)
read_status() {
    local status
    status=$(spotyt status "$@") || print_error "$status"
    NAME=$(sed -n 's/^\[INFO\] Name: //p' <<< "$status")
    EARLIER_SONGS=$(sed -n 's/^\[INFO\] Earlier run: \([0-9]*\) songs$/\1/p' <<< "$status")
}

# Returns 0 to continue the earlier run, 1 to start fresh
should_resume() {
    if [[ "$RESUME_MODE" == "fresh" ]]; then
        return 1
    fi
    if [[ -z "$EARLIER_SONGS" ]]; then
        if [[ "$RESUME_MODE" == "resume" ]]; then
            print_warning "No earlier run to resume - starting fresh"
        fi
        return 1
    fi
    if [[ "$RESUME_MODE" == "ask" ]]; then
        # Can't ask without a terminal
        [[ -t 0 ]] || return 1
        echo "Found an earlier run with $EARLIER_SONGS songs: out/${NAME}-enriched.json"
        echo "Resuming won't pick up songs added to Spotify since then."
        read -p "Resume it? (Y/n): " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Nn]$ ]]; then
            return 1
        fi
    fi
    print_success "Resuming out/${NAME}-enriched.json ($EARLIER_SONGS songs) - skipping export and search"
}

create_youtube_playlist() {
    read -p "Do you want to create a YouTube playlist? (y/n): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_step "Skipping YouTube playlist creation"
        return
    fi
    # The name still means the same playlist after a long download, a number may not
    local playlist="$NAME"
    [[ ! "$NAME" =~ ^([0-9]+$|http) ]] || playlist="$PLAYLIST"
    if spotyt push "$playlist" "${DEBUG[@]}"; then
        print_success "YouTube playlist created successfully"
    else
        print_warning "YouTube playlist was not created or is not complete, see above (this is optional)"
    fi
}

main() {
    print_banner "$BLUE" "    SpotifyToYT Pipeline Script"
    check_python

    local what
    if [[ "$LIKED_SONGS" == true ]]; then
        what=(--liked-songs)
    else
        if [[ -z "$PLAYLIST" ]]; then
            show_usage
            spotyt list "${DEBUG[@]}"
            echo ""
            read -p "Enter playlist name, URL, or index: " -r PLAYLIST
        fi
        what=("$PLAYLIST")
    fi

    read_status "${what[@]}"
    # A few liked songs are always a new run
    [[ ${#LIMIT[@]} -eq 0 ]] || EARLIER_SONGS=""

    local fresh=()
    should_resume || fresh=(--fresh)
    print_step "Exporting, searching and downloading..."
    spotyt run "${what[@]}" "${LIMIT[@]}" "${fresh[@]}" "${DEBUG[@]}" || print_error "The pipeline stopped, see above"
    # The liked songs are named after the day of the export
    [[ "$LIKED_SONGS" == false ]] || read_status "${what[@]}"

    create_youtube_playlist

    print_banner "$GREEN" "           Pipeline Complete!"
    echo "Files created:"
    echo "  Enriched JSON: out/${NAME}-enriched.json"
    echo "  Songs folder: songs/${NAME}"
    echo ""
    echo "Total songs downloaded: $(find "songs/${NAME}" -name "*.mp3" | wc -l)"
    echo ""
    print_success "Pipeline completed successfully!"
}

main
