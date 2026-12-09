#!/usr/bin/env bash
# Build SoundCraft's command-line tool (soundcraft-cli) from source and install it into ~/.cargo/bin.
# Needs Rust 1.95+ (https://rustup.rs) and, on Linux, the ALSA headers (libasound2-dev / alsa-lib-devel).
set -euo pipefail
REF="${SOUNDCRAFT_REF:-main}"
DIR="${SOUNDCRAFT_DIR:-$HOME/.local/src/soundcraft}"
if [ ! -d "$DIR/.git" ]; then
  git clone --depth 1 --branch "$REF" https://github.com/storytold/soundcraft "$DIR"
else
  git -C "$DIR" fetch --depth 1 origin "$REF" && git -C "$DIR" checkout -q FETCH_HEAD
fi
cargo install --path "$DIR/apps/soundcraft-cli" --locked
echo "installed: $(command -v soundcraft-cli || echo "$HOME/.cargo/bin/soundcraft-cli")"
