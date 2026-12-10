#!/bin/sh
# Remove what install.sh added.
set -eu
DEST="${SUNO2DAW_HOME:-$HOME/.local/share/suno2daw}"
BIN="${BIN_DIR:-$HOME/.local/bin}"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
for tool in suno2daw soundcraft soundcraft-cli; do
  case "$(readlink "$BIN/$tool" 2>/dev/null)" in "$DEST"/*) rm -f "$BIN/$tool" ;; esac
done
rm -f "$APPS/suno2daw-soundcraft.desktop"
rm -rf "$DEST"
echo "suno2daw removed. Your song projects were not touched."
