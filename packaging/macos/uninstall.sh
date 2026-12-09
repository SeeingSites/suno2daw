#!/bin/sh
# Remove suno2daw. SoundCraft.app stays unless you pass --soundcraft.
set -e
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
rm -f /usr/local/bin/suno2daw
[ "$(readlink /usr/local/bin/soundcraft-cli 2>/dev/null)" = /Applications/SoundCraft.app/Contents/MacOS/soundcraft-cli ] && rm -f /usr/local/bin/soundcraft-cli
if [ "${1:-}" = "--soundcraft" ]; then
  rm -rf /Applications/SoundCraft.app
  pkgutil --forget com.seeingsites.suno2daw.soundcraft >/dev/null 2>&1 || true
fi
pkgutil --forget com.seeingsites.suno2daw >/dev/null 2>&1 || true
rm -rf /opt/suno2daw
echo "suno2daw removed"
