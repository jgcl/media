#!/bin/sh
set -eu

# Preserve 300 GB (decimal) after accepting the announced release.
size_bytes=${1:-}
case "$size_bytes" in
    ''|*[!0-9]*) exit 1 ;;
esac
[ "$size_bytes" -gt 0 ]
available_kib=$(df -Pk /media/downloads | awk 'END {print $4}')
[ "$size_bytes" -le "$((available_kib * 1024 - 300000000000))" ]
