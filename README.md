# Sound Panel

A small GNOME-style sound app for Linux desktops running **PipeWire**, with
system-wide **RNNoise** microphone noise cancelling that every app gets
automatically.

- **Volume tab**: output and microphone pickers, a slider for every app that
  is playing, which apps are using the mic (and whether they get noise
  cancelling), and the volume each app will *start* at next time. That last
  one answers "why is this app always quiet?"
- **Quick switches**: turn noise cancelling, or any device's output or mic,
  off and back on with one click. Good for tracking down "which device is
  doing this?" problems.
- **Noise Cancelling tab**: on/off, live level meters (your mic next to what
  apps hear), presets and sliders that apply instantly, and a 6-second
  "hear the difference" recording.

Noise cancelling runs locally on your CPU (a few percent of one core), adds
about 10 ms of delay, and nothing leaves your computer.

## How noise cancelling reaches every app

The installer creates WirePlumber
[smart filters](https://pipewire.pages.freedesktop.org/wireplumber/policies/smart_filters.html)
running the RNNoise plugin:

| Filter | Purpose |
|---|---|
| `RNNoise (automatic)` | No fixed mic: wraps whatever mic is currently the default and follows it when you switch mics or unplug a headset. |
| `RNNoise · <mic> (automatic)`, one per mic | Bound to that mic, so an app that explicitly picks it is still routed through RNNoise. |

So it does not matter whether an app records from "Default", from a specific
mic, or (by accident) from one of the RNNoise entries. `tests/routing_matrix.py`
checks 44 combinations of app type (PipeWire, PulseAudio and ALSA apps), mic
choice and situation (default changed, RNNoise picked as default, mic
unplugged).

The RNNoise entries appear in your desktop's input list, because hiding them
makes PulseAudio-based apps (most browsers and desktop apps) unable to record.
**Leave a real mic selected there.** If an RNNoise entry is picked as the
system default anyway, the Sound app switches back to a real mic.

Bought a new headset? Open the Noise Cancelling tab and press
**Add new mics** to give it its own filter. (It is cleaned as the default mic
even before that.)

## Requirements

- PipeWire with **WirePlumber 0.5+** and PipeWire's `filter-chain.service`
  (ships with PipeWire; on Debian/Ubuntu it is in `pipewire-bin`)
- Python 3 with GTK 4 and libadwaita 1.6+:
  - Debian/Ubuntu: `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`
  - Fedora: `sudo dnf install python3-gobject gtk4 libadwaita`
  - Arch: `sudo pacman -S python-gobject gtk4 libadwaita`
- x86-64 (the upstream RNNoise plugin release is x86-64 only)

Tested on Ubuntu 26.04 (PipeWire 1.6, WirePlumber 0.5.13, GNOME, Wayland).

## Install

```sh
git clone https://github.com/DrKamsheh/pipewire-sound-panel
cd pipewire-sound-panel
./install.sh            # or: ./install.sh --no-noise-cancelling
```

Everything is installed under your home directory; no root needed. Open
**Sound** from your app launcher. Right-clicking its dock icon offers
"Noise Cancelling" as a shortcut.

Uninstall with `./uninstall.sh`.

## Troubleshooting tips

Lessons from building this, in case they save you an afternoon:

- **Distant noise gets picked up loudly / volume pumps.** Many cheap USB
  headsets have hardware *Auto Gain Control*. Check with
  `amixer -c <card> contents` and turn it off with
  `amixer -c <card> sset 'Auto Gain Control' off`; then save with
  `sudo alsactl store`, or it comes back when replugged.
- **Bluetooth headphones suddenly sound mono and muffled.** Something
  recorded from their mic, which switches them to the low-quality headset
  (call) profile. Turn the headset's microphone off in Quick switches: they
  then stay in high-quality mode (this sets WirePlumber's
  `bluetooth.autoswitch-to-headset-profile` to false and reconnects them).
- **Chromium-based apps keep changing your mic volume.** Chromium's WebRTC
  auto-gain does that. Start the app with
  `QTWEBENGINE_CHROMIUM_FLAGS=--disable-features=WebRtcAllowInputVolumeAdjustment`
  (Qt WebEngine apps) or `--disable-features=WebRtcAllowInputVolumeAdjustment`
  (Chrome/Electron).
- **An app records only silence.** Look at "Remembered app volumes" in the
  Volume tab and at `~/.local/state/wireplumber/stream-properties`: WirePlumber
  restores each app's last volume, and a saved 0 keeps it silent. Some mixer
  apps can set new recording streams to 0; close them and restart the app.

## Tests

```sh
python3 tests/routing_matrix.py   # needs 2+ mics; close the Sound app first
```

It changes your default mic and briefly switches one device off, then
restores both.

## Credits and licenses

Sound Panel itself is MIT-licensed (see [LICENSE](LICENSE)). It does **not**
include third-party code or binaries; it uses:

- **[RNNoise](https://github.com/xiph/rnnoise)** by Jean-Marc Valin / Xiph.Org
  (BSD-3-Clause): the noise suppression algorithm.
- **[noise-suppression-for-voice](https://github.com/werman/noise-suppression-for-voice)**
  by werman (GPL-3.0): the LADSPA plugin that runs RNNoise. `install.sh`
  downloads its official v1.22 release from GitHub, verifies the SHA-256 and
  installs it to `~/.local/lib/ladspa/`. It is not redistributed here and is
  loaded by PipeWire, not linked into Sound Panel.
- **PipeWire**, **WirePlumber** (MIT), **GTK 4** and **libadwaita** (LGPL)
  as system dependencies.

Not affiliated with or endorsed by the PipeWire, GNOME or RNNoise projects or
any hardware maker. Product names are used only to describe compatibility.
