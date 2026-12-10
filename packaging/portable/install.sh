#!/bin/sh
# Install suno2daw from this unpacked folder, for your user only (no root needed):
#   ./install.sh
# Copies the folder to ~/.local/share/suno2daw (or $SUNO2DAW_HOME), links suno2daw (and soundcraft,
# soundcraft-cli unless you already have them) into ~/.local/bin, and adds SoundCraft to the app menu.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${SUNO2DAW_HOME:-$HOME/.local/share/suno2daw}"
BIN="${BIN_DIR:-$HOME/.local/bin}"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

if [ "$HERE" != "$DEST" ]; then
  echo "Copying to $DEST ..."
  rm -rf "$DEST"
  mkdir -p "$(dirname "$DEST")"
  cp -a "$HERE" "$DEST"
fi
mkdir -p "$BIN"
ln -sf "$DEST/bin/suno2daw" "$BIN/suno2daw"
for tool in soundcraft soundcraft-cli; do
  [ -e "$DEST/bin/$tool" ] || continue
  if [ ! -e "$BIN/$tool" ] || [ "$(readlink "$BIN/$tool" 2>/dev/null)" = "$DEST/bin/$tool" ]; then
    ln -sf "$DEST/bin/$tool" "$BIN/$tool"
  else
    echo "Left your existing $BIN/$tool alone (suno2daw uses its own copy)."
  fi
done
if [ -x "$DEST/soundcraft/bin/soundcraft" ]; then
  mkdir -p "$APPS"
  cat > "$APPS/suno2daw-soundcraft.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=SoundCraft (suno2daw)
Comment=Open suno2daw sessions
Exec="$DEST/soundcraft/bin/soundcraft" %F
Icon=$DEST/soundcraft/share/icons/hicolor/256x256/apps/ai.storyteller.soundcraft.png
Categories=AudioVideo;Audio;Music;
Terminal=false
DESKTOP
fi

echo
"$DEST/bin/suno2daw" doctor || true
echo
case ":$PATH:" in
  *":$BIN:"*) echo "Done. Try:  suno2daw run ~/Music/song.mp3 -o ~/Music/song" ;;
  *) echo "Done. $BIN is not on your PATH yet: add this line to ~/.bashrc or ~/.zshrc, then open a new terminal:"
     echo "  export PATH=\"$BIN:\$PATH\"" ;;
esac
