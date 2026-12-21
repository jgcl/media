#!/bin/sh
set -eu

# Reserve 25 GiB after accepting a torrent of up to 3 GB.
available_kib=$(df -Pk /media/downloads | awk 'END {print $4}')
[ "$available_kib" -ge "$((28 * 1024 * 1024))" ]
