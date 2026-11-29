#!/bin/sh
set -eu
exec "$(dirname "$0")/swipe-clean" --lan --files-only
