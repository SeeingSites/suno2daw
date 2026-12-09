#!/usr/bin/env bash
# Build the macOS installer package (Apple silicon). Run on a Mac from the repository root:
#     packaging/macos/build-pkg.sh            -> dist/suno2daw-<version>-macos-arm64.pkg
#
# What the package installs:
#   /opt/suno2daw/            Python 3.11 (standalone), a venv with suno2daw + Demucs + Basic Pitch,
#                             the Demucs htdemucs_6s weights (works offline), bin/suno2daw, uninstall.sh
#   /Applications/SoundCraft.app   the official signed + notarized SoundCraft release (it carries soundcraft-cli)
#   /usr/local/bin/suno2daw, /usr/local/bin/soundcraft-cli   links (postinstall)
#
# Needs: uv (https://docs.astral.sh/uv/), gh (to fetch the SoundCraft release), sudo (the venv is built in
# place at /opt/suno2daw because Python venvs can't be moved after creation).
set -euo pipefail

PREFIX=/opt/suno2daw
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT_DIR/pyproject.toml" | head -1)"
ARCH="$(uname -m)"; [ "$ARCH" = "arm64" ] || { echo "build on Apple silicon (got $ARCH)"; exit 1; }
WORK="$ROOT_DIR/build/macos"
DIST="$ROOT_DIR/dist"
PKG="$DIST/suno2daw-$VERSION-macos-arm64.pkg"
SOUNDCRAFT_TAG="${SOUNDCRAFT_TAG:-}"   # empty = latest release

rm -rf "$WORK"; mkdir -p "$WORK" "$DIST"
sudo rm -rf "$PREFIX"; sudo mkdir -p "$PREFIX"; sudo chown "$(id -u):$(id -g)" "$PREFIX"

echo "== Python 3.11 and suno2daw into $PREFIX"
export UV_PYTHON_INSTALL_DIR="$PREFIX/python" UV_CACHE_DIR="$WORK/uv-cache"
uv python install 3.11
PY="$(uv python find --python-preference only-managed 3.11)"
case "$PY" in "$PREFIX"/*) ;; *) echo "managed Python landed outside $PREFIX: $PY"; exit 1;; esac
uv venv --python "$PY" "$PREFIX/venv"
uv pip install --python "$PREFIX/venv/bin/python" "$ROOT_DIR[all]"

echo "== Demucs weights (htdemucs_6s) into $PREFIX/models"
TORCH_HOME="$PREFIX/models" "$PREFIX/venv/bin/python" -c "from demucs.pretrained import get_model; get_model('htdemucs_6s')"

mkdir -p "$PREFIX/bin"
cat > "$PREFIX/bin/suno2daw" <<'SH'
#!/bin/sh
# suno2daw launcher: offline Demucs weights, and the soundcraft-cli inside SoundCraft.app.
export TORCH_HOME="${TORCH_HOME:-/opt/suno2daw/models}"
if [ -z "${SOUNDCRAFT_CLI:-}" ] && [ -x /Applications/SoundCraft.app/Contents/MacOS/soundcraft-cli ]; then
  export SOUNDCRAFT_CLI=/Applications/SoundCraft.app/Contents/MacOS/soundcraft-cli
fi
exec /opt/suno2daw/venv/bin/suno2daw "$@"
SH
chmod 755 "$PREFIX/bin/suno2daw"
cp "$ROOT_DIR/packaging/macos/uninstall.sh" "$PREFIX/uninstall.sh"; chmod 755 "$PREFIX/uninstall.sh"
cp "$ROOT_DIR/LICENSE" "$PREFIX/LICENSE"
cp "$ROOT_DIR/docs/WALKTHROUGH.md" "$PREFIX/WALKTHROUGH.md"
find "$PREFIX" -name '__pycache__' -type d -prune -exec rm -rf {} +

echo "== SoundCraft.app (official release)"
mkdir -p "$WORK/dmg" "$WORK/app-root"
gh release download ${SOUNDCRAFT_TAG:+"$SOUNDCRAFT_TAG"} -R storytold/soundcraft -p '*-macos-universal.dmg' -D "$WORK/dmg"
DMG="$(ls "$WORK"/dmg/*.dmg | head -1)"
MNT="$WORK/mnt"; mkdir -p "$MNT"
hdiutil attach -nobrowse -readonly -mountpoint "$MNT" "$DMG" >/dev/null
APP="$(find "$MNT" -maxdepth 2 -name '*.app' -print | head -1)"
ditto "$APP" "$WORK/app-root/SoundCraft.app"
hdiutil detach "$MNT" >/dev/null
codesign --verify --deep --strict "$WORK/app-root/SoundCraft.app"
test -x "$WORK/app-root/SoundCraft.app/Contents/MacOS/soundcraft-cli"
basename "$DMG" > "$PREFIX/SOUNDCRAFT_VERSION"

echo "== packages"
pkgbuild --root "$PREFIX" --install-location "$PREFIX" --identifier com.seeingsites.suno2daw \
  --version "$VERSION" --scripts "$ROOT_DIR/packaging/macos/scripts" "$WORK/suno2daw-core.pkg"
pkgbuild --analyze --root "$WORK/app-root" "$WORK/app.plist"
plutil -replace 0.BundleIsRelocatable -bool NO "$WORK/app.plist"
pkgbuild --root "$WORK/app-root" --component-plist "$WORK/app.plist" --install-location /Applications \
  --identifier com.seeingsites.suno2daw.soundcraft --version "$VERSION" "$WORK/soundcraft-app.pkg"

sed "s/@VERSION@/$VERSION/g" "$ROOT_DIR/packaging/macos/distribution.xml" > "$WORK/distribution.xml"
productbuild --distribution "$WORK/distribution.xml" --resources "$ROOT_DIR/packaging/macos/resources" \
  --package-path "$WORK" "$PKG"
ls -lh "$PKG"
echo "$PKG"
