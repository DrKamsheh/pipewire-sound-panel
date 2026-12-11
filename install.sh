#!/usr/bin/env bash
# Installs Sound Panel for the current user (no root needed).
#
#   ./install.sh                     app + RNNoise noise cancelling
#   ./install.sh --with-deepfilternet    also the Strong engine (DeepFilterNet),
#                                        best in loud noise; uses more CPU
#   ./install.sh --no-noise-cancelling   app only
#
# Everything goes under your home directory; ./uninstall.sh removes it.
set -euo pipefail

APP_ID=io.github.drkamsheh.SoundPanel
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.local/share/sound-panel"
DESKTOP="$HOME/.local/share/applications/$APP_ID.desktop"
LADSPA_DIR="$HOME/.local/lib/ladspa"

# RNNoise LADSPA plugin from werman/noise-suppression-for-voice (GPL-3.0).
# It is downloaded from the upstream release, not redistributed by this repo.
RNNOISE_VERSION=v1.22
RNNOISE_URL="https://github.com/werman/noise-suppression-for-voice/releases/download/$RNNOISE_VERSION/linux-rnnoise.zip"
RNNOISE_SHA256=df97df45a4ce81709ec20db75d3f771e4fcad33c5b863d1c29a87e9a49f186aa

# Optional Strong engine: DeepFilterNet LADSPA plugin (MIT/Apache-2.0), official
# release from Rikorose/DeepFilterNet; downloaded, not redistributed.
DFN_VERSION=v0.5.6
DFN_FILE=libdeep_filter_ladspa-0.5.6-x86_64-unknown-linux-gnu.so
DFN_URL="https://github.com/Rikorose/DeepFilterNet/releases/download/$DFN_VERSION/$DFN_FILE"
DFN_SHA256=2ca3205c2911d389604a826a240e745597d50252b5cab81c8248252b335e2236

NOISE=1
DFN=0
for arg in "$@"; do
  case "$arg" in
    --no-noise-cancelling) NOISE=0 ;;
    --with-deepfilternet) DFN=1 ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

# --- requirements ----------------------------------------------------------
for cmd in pipewire wireplumber wpctl pw-dump pw-cli pw-cat python3; do
  command -v "$cmd" >/dev/null || fail "'$cmd' not found. Sound Panel needs PipeWire + WirePlumber."
done
wp=$(wireplumber --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | tail -n1)
case "$wp" in
  0.[0-4].*|'') fail "WirePlumber 0.5 or newer is required (found: ${wp:-unknown})." ;;
esac
python3 - <<'EOF' || fail "GTK 4 + libadwaita for Python are missing.
  Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
  Fedora:        sudo dnf install python3-gobject gtk4 libadwaita
  Arch:          sudo pacman -S python-gobject gtk4 libadwaita"
import gi
gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1')
from gi.repository import Adw
assert (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 6), 'libadwaita >= 1.6 needed'
EOF

# --- app -------------------------------------------------------------------
say "Installing the app to $DEST"
mkdir -p "$DEST" "$(dirname "$DESKTOP")"
install -m 644 "$SRC"/sound_panel/*.py "$DEST/"
chmod 755 "$DEST/sound.py"
sed "s|@DEST@|$DEST|g" "$SRC/data/sound-panel.desktop.in" > "$DESKTOP"
update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true

# --- noise cancelling --------------------------------------------------------
if [ "$NOISE" = 1 ]; then
  systemctl --user cat filter-chain.service >/dev/null 2>&1 \
    || fail "PipeWire's filter-chain.service was not found (it ships with PipeWire;
  on Debian/Ubuntu it is in pipewire-bin). Or install with --no-noise-cancelling."

  if [ ! -f "$LADSPA_DIR/librnnoise_ladspa.so" ]; then
    say "Downloading the RNNoise plugin ($RNNOISE_VERSION, GPL-3.0) from GitHub"
    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    curl -fsSL -o "$tmp/rnnoise.zip" "$RNNOISE_URL" || fail "download failed: $RNNOISE_URL"
    echo "$RNNOISE_SHA256  $tmp/rnnoise.zip" | sha256sum -c --quiet \
      || fail "checksum mismatch for the downloaded plugin; not installing it."
    python3 -I -c "
import sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
open(sys.argv[2], 'wb').write(z.read('linux-rnnoise/ladspa/librnnoise_ladspa.so'))
" "$tmp/rnnoise.zip" "$tmp/librnnoise_ladspa.so"
    mkdir -p "$LADSPA_DIR"
    install -m 644 "$tmp/librnnoise_ladspa.so" "$LADSPA_DIR/"
    touch "$DEST/.installed-plugin"   # so uninstall.sh knows it may remove it
  else
    say "RNNoise plugin already present in $LADSPA_DIR"
  fi

  if [ "$DFN" = 1 ]; then
    if [ ! -f "$LADSPA_DIR/libdeep_filter_ladspa.so" ]; then
      say "Downloading the DeepFilterNet plugin ($DFN_VERSION, MIT/Apache-2.0, ~53 MB) from GitHub"
      tmp2=$(mktemp -d)
      curl -fsSL -o "$tmp2/$DFN_FILE" "$DFN_URL" || { rm -rf "$tmp2"; fail "download failed: $DFN_URL"; }
      echo "$DFN_SHA256  $tmp2/$DFN_FILE" | sha256sum -c --quiet \
        || { rm -rf "$tmp2"; fail "checksum mismatch for the DeepFilterNet plugin; not installing it."; }
      mkdir -p "$LADSPA_DIR"
      install -m 644 "$tmp2/$DFN_FILE" "$LADSPA_DIR/libdeep_filter_ladspa.so"
      rm -rf "$tmp2"
      touch "$DEST/.installed-dfn"   # so uninstall.sh knows it may remove it
    else
      say "DeepFilterNet plugin already present in $LADSPA_DIR"
    fi
    python3 -I -c "
import sys; sys.path.insert(0, sys.argv[1])
import filters
st = filters._settings(); st['engine'] = 'deepfilter'
import json, os; os.makedirs(filters.pw.STATE_DIR, exist_ok=True)
json.dump(st, open(filters.SETTINGS, 'w'), indent=1)
" "$DEST"
  fi

  say "Setting up noise cancelling ($([ "$DFN" = 1 ] && echo Strong / DeepFilterNet || echo Standard / RNNoise))"
  python3 "$DEST/filters.py"
  systemctl --user enable filter-chain.service >/dev/null 2>&1 || true
  systemctl --user restart filter-chain.service

  # small helper that applies per-mic settings to the filter (tuner.py)
  mkdir -p "$HOME/.config/systemd/user"
  sed "s|@DEST@|$DEST|" "$SRC/data/sound-panel-tuner.service.in" \
    > "$HOME/.config/systemd/user/sound-panel-tuner.service"
  systemctl --user daemon-reload
  systemctl --user enable --now sound-panel-tuner.service >/dev/null 2>&1 || true
fi

say "Done. Open \"Sound\" from your app launcher (and pin it to the dock if you like)."
if [ "$NOISE" = 1 ]; then
  echo "    Noise cancelling is on for every app. In your desktop's mic list, keep a"
  echo "    real mic selected; the \"Noise cancelling (automatic...)\" entry is not meant to be picked."
fi
