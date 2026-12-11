#!/usr/bin/env bash
# Removes Sound Panel and its noise-cancelling filters for the current user.
# Device profiles you changed with Quick switches are left as they are
# (turn devices back on in the app first, or with your desktop's settings).
set -euo pipefail

APP_ID=io.github.drkamsheh.SoundPanel
DEST="$HOME/.local/share/sound-panel"
CONF="$HOME/.config/pipewire/filter-chain.conf.d/60-sound-panel-rnnoise.conf"

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }

if [ -e "$CONF" ] || [ -e "$CONF.disabled" ]; then
  say "Removing the RNNoise filters"
  rm -f "$CONF" "$CONF.disabled"
  systemctl --user restart filter-chain.service 2>/dev/null || true
fi

if [ -f "$DEST/.installed-plugin" ]; then
  say "Removing the RNNoise plugin this installer downloaded"
  rm -f "$HOME/.local/lib/ladspa/librnnoise_ladspa.so"
fi
if [ -f "$DEST/.installed-dfn" ]; then
  say "Removing the DeepFilterNet plugin this installer downloaded"
  rm -f "$HOME/.local/lib/ladspa/libdeep_filter_ladspa.so"
fi

say "Removing the app"
rm -rf "$DEST" "$HOME/.local/state/sound-panel" "$HOME/.cache/sound-panel"
rm -f "$HOME/.local/share/applications/$APP_ID.desktop"

# per-mic settings helper
if [ -f "$HOME/.config/systemd/user/sound-panel-tuner.service" ]; then
  systemctl --user disable --now sound-panel-tuner.service >/dev/null 2>&1 || true
  rm -f "$HOME/.config/systemd/user/sound-panel-tuner.service"
  systemctl --user daemon-reload || true
fi

# WirePlumber setting changed by the app's simple (one-filter) mode.
wpctl settings --delete linking.follow-default-target >/dev/null 2>&1 || true
wpctl settings linking.follow-default-target true >/dev/null 2>&1 || true

# Bluetooth call mode (headset mics), if the app had switched it off.
BT_CONF="$HOME/.config/wireplumber/wireplumber.conf.d/60-sound-panel-bluetooth.conf"
if [ -f "$BT_CONF" ]; then
  rm -f "$BT_CONF"
  systemctl --user restart wireplumber || true
  echo "Bluetooth headset microphones re-enabled (reconnect your headset to see them)."
fi
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

say "Done."
