#!/bin/bash
# Old place of tools/resume_download.sh, so that existing commands keep working
exec bash "$(dirname "${BASH_SOURCE[0]}")/../tools/resume_download.sh" "$@"
