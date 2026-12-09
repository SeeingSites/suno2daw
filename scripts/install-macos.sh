#!/usr/bin/env bash
# suno2daw installer for macOS (Apple silicon or Intel), no admin rights needed:
#     curl -fsSL https://raw.githubusercontent.com/SeeingSites/suno2daw/main/scripts/install-macos.sh | bash
#
# Installs into ~/.suno2daw (its own Python 3.11, suno2daw, Demucs, Basic Pitch, the separation model),
# puts `suno2daw` in ~/.local/bin, and installs SoundCraft.app (official signed release) into
# /Applications, or ~/Applications when /Applications isn't writable, unless it is already there.
#
# Options (environment variables):
#   SUNO2DAW_HOME=dir      install somewhere else (default ~/.suno2daw)
#   SUNO2DAW_SOURCE=spec   what to pip-install (default: this repo's main branch; a local checkout path works)
#   SKIP_SOUNDCRAFT=1      don't install SoundCraft.app
#   SKIP_MODELS=1          don't pre-download the Demucs weights (they download on first use instead)
set -euo pipefail

say() { printf '\033[1m==> %s\033[0m\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || die "this installer is for macOS (see README for Linux)"
HOME_DIR="${SUNO2DAW_HOME:-$HOME/.suno2daw}"
SOURCE="${SUNO2DAW_SOURCE:-git+https://github.com/SeeingSites/suno2daw}"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$HOME_DIR" "$BIN_DIR"

if ! command -v uv >/dev/null 2>&1; then
  say "Installing uv (Python manager) from astral.sh"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi
command -v uv >/dev/null || die "uv did not install; see https://docs.astral.sh/uv/"

say "Python 3.11 and suno2daw into $HOME_DIR (PyTorch is large: expect a few minutes)"
export UV_PYTHON_INSTALL_DIR="$HOME_DIR/python"
uv python install 3.11
uv venv --allow-existing --python "$(uv python find --python-preference only-managed 3.11)" "$HOME_DIR/venv"
case "$SOURCE" in
  git+*|http*) SPEC="suno2daw[all] @ $SOURCE" ;;
  *) SPEC="$SOURCE[all]" ;;
esac
uv pip install --python "$HOME_DIR/venv/bin/python" "$SPEC"

if [ -z "${SKIP_MODELS:-}" ]; then
  say "Downloading the Demucs separation model (~80 MB)"
  TORCH_HOME="$HOME_DIR/models" "$HOME_DIR/venv/bin/python" -c \
    "from demucs.pretrained import get_model; get_model('htdemucs_6s')"
fi

cat > "$BIN_DIR/suno2daw" <<SH
#!/bin/sh
export TORCH_HOME="\${TORCH_HOME:-$HOME_DIR/models}"
for app in /Applications/SoundCraft.app "\$HOME/Applications/SoundCraft.app"; do
  if [ -z "\${SOUNDCRAFT_CLI:-}" ] && [ -x "\$app/Contents/MacOS/soundcraft-cli" ]; then
    export SOUNDCRAFT_CLI="\$app/Contents/MacOS/soundcraft-cli"
  fi
done
exec "$HOME_DIR/venv/bin/suno2daw" "\$@"
SH
chmod 755 "$BIN_DIR/suno2daw"

if [ -z "${SKIP_SOUNDCRAFT:-}" ]; then
  if [ -d /Applications/SoundCraft.app ] || [ -d "$HOME/Applications/SoundCraft.app" ]; then
    say "SoundCraft.app already installed"
  else
    say "Downloading SoundCraft (latest official release)"
    URL="$("$HOME_DIR/venv/bin/python" - <<'PY'
import json, urllib.request
rel = json.load(urllib.request.urlopen("https://api.github.com/repos/storytold/soundcraft/releases/latest"))
print(next(a["browser_download_url"] for a in rel["assets"] if a["name"].endswith("-macos-universal.dmg")))
PY
)"
    TMP="$(mktemp -d)"
    curl -fL --progress-bar -o "$TMP/soundcraft.dmg" "$URL"
    hdiutil attach -nobrowse -readonly -mountpoint "$TMP/mnt" "$TMP/soundcraft.dmg" >/dev/null
    APP="$(find "$TMP/mnt" -maxdepth 2 -name '*.app' -print | head -1)"
    DEST=/Applications; [ -w "$DEST" ] || { DEST="$HOME/Applications"; mkdir -p "$DEST"; }
    ditto "$APP" "$DEST/SoundCraft.app"
    hdiutil detach "$TMP/mnt" >/dev/null
    rm -rf "$TMP"
    say "SoundCraft installed in $DEST"
  fi
fi

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) say "Add $BIN_DIR to your PATH:  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.zshrc && source ~/.zshrc" ;;
esac
"$BIN_DIR/suno2daw" doctor || true
say "Done. Try:  suno2daw run ~/Downloads/song.mp3 -o ~/Music/my-song"
