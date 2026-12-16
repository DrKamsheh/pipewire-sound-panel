<h1 align="center">Sound Panel</h1>

<p align="center">
  <b>Noise cancelling for your microphone on Linux, in every app, plus a simple per-app volume mixer.</b><br>
  Free and open source. Runs offline on your own computer. For PipeWire desktops (Ubuntu, Fedora, Debian, Arch and more).
</p>

<p align="center">
  <img src="docs/screenshots/volume-light.png" width="48%" alt="Sound Panel volume mixer: quick switches, output and microphone, per-app volume, apps using the microphone">
  &nbsp;
  <img src="docs/screenshots/noise-dark.png" width="48%" alt="Sound Panel noise cancelling tab: strength (RNNoise or DeepFilterNet), live mic meters, test recording">
</p>

---

## What it does

**Removes background noise from your microphone.** Keyboard clicks, fans,
traffic, people talking in the next room, a TV: Sound Panel filters them out
before any app hears your mic. It works in **every app at once**: video calls
(Zoom, Google Meet, Microsoft Teams, Discord, Slack, WhatsApp), voice notes,
dictation, recording and streaming apps, browsers. You set it up once and
don't configure each app.

**Shows every app's volume in one place.** Ever wondered why one app is
always quiet? Linux remembers a separate volume for every app. Sound Panel
shows them all, including the volume an app will *start* at next time, and
warns you about the quiet ones.

**Lets you switch devices off with one click.** Turn off a headset's speaker,
a Bluetooth headset's microphone, or noise cancelling itself, to find out
which device is causing a problem. Switch it back on just as easily.

It uses open-source AI models made for exactly this, with two strengths:

- **Standard ([RNNoise](https://github.com/xiph/rnnoise))**: very light
  (a few percent of one core, ~10 ms delay). Great in rooms and offices.
- **Strong ([DeepFilterNet](https://github.com/Rikorose/DeepFilterNet))**:
  much better in loud noise such as streets and traffic, and keeps your voice
  natural where RNNoise starts to sound robotic. Heavier (roughly half to two
  thirds of one core while recording, ~40 ms delay). Optional.

Both run on your own processor and **nothing is sent to the internet**: a
free, private alternative to paid noise-cancelling apps.

## Who it's for

- **Anyone on calls from Linux** who is tired of hearing "you have some
  background noise".
- **Remote workers, students and teachers** in shared or noisy rooms.
- **Podcasters, streamers and people who record voice notes or dictate**,
  who want a cleaner voice without extra hardware.
- **People with a cheap or built-in microphone**, which picks up the room
  more than your voice.
- **Anyone confused by Linux sound settings**: the volume mixer explains in
  plain words what is happening and what to change.

You don't need to know anything about PipeWire. Install it, and noise
cancelling is on.

## Screenshots

| Volume tab (light) | Noise Cancelling tab (light) |
|---|---|
| ![Volume tab: per-app volume, devices, quick switches](docs/screenshots/volume-light.png) | ![Noise Cancelling tab: live meters, presets, sliders](docs/screenshots/noise-light.png) |

| Volume tab (dark) | Noise Cancelling tab (dark) |
|---|---|
| ![Volume tab in dark mode](docs/screenshots/volume-dark.png) | ![Noise Cancelling tab in dark mode](docs/screenshots/noise-dark.png) |

<sub>Screenshots use made-up demo devices and apps (`tools/screenshots.py`).</sub>

## Features

**Noise Cancelling tab**
- One switch to turn noise cancelling on or off for the whole computer.
- **Strength**: Standard (RNNoise) or Strong (DeepFilterNet), switchable any
  time.
- **Live meters**: what your mic hears next to what apps hear. When you stop
  talking, the second bar drops to zero while the first still shows the room.
- For Standard: **presets** (Gentle, Balanced, Strong) and sliders that
  apply instantly, while you talk.
- **Hear the difference**: records 6 seconds before and after cleaning.
- Shows which mic is being cleaned and which apps are using it.

**Volume tab**
- Choose your speakers/headphones and your microphone.
- **Live level** for each: the mic icon fills up as you talk, the speaker
  icon as sound plays, with a percentage. Check a device works before
  starting a call. **Test** buttons: the output one says "front left",
  "front right"; the mic one records 4 seconds and plays them back.
- **Muted mic warning**: if your mic is muted (the mic-mute key, GNOME,
  or an app), a banner at the top says so and has an **Unmute** button.
- **Always use this mic when connected**: pick a favourite mic (say, your
  headset). Whenever it's plugged in, Sound Panel switches to it within about
  2 seconds, even if an app or the system picked another one.
- A volume slider for every app that is playing sound.
- Which apps are using your microphone, and whether each one is getting the
  noise-cancelled sound. Apps that give no name of their own
  (e.g. ones showing as "cpal-pulseaudio-1234") are shown by their real name.
- **Remembered app volumes**: the level each app starts at, so you can spot
  why an app is always quiet.
- **Quick switches**: turn any device's output or microphone off and on.
- **Speakers: sound card switch**: shows the sound card's own speaker
  switch, which system volume settings don't show. If it is off, the speakers
  are silent at any volume; one click turns it back on.

## Supported systems

Sound Panel needs a Linux desktop that uses **PipeWire** with
**WirePlumber 0.5 or newer**, and **GTK 4 with libadwaita 1.6 or newer** for
the window. Most current distributions qualify:

| System | Works? | Notes |
|---|---|---|
| **Ubuntu 26.04 LTS** | ✅ Yes | Tested. Also Ubuntu 24.10 – 25.10 |
| **Debian 13 "trixie"** and newer | ✅ Yes | |
| **Fedora 41** and newer | ✅ Yes | |
| **Arch Linux** | ✅ Yes | |
| **openSUSE Tumbleweed** | ✅ Yes | |
| Other distros with WirePlumber 0.5+ and libadwaita 1.6+ | ✅ Should work | Check with `wireplumber --version` |
| Ubuntu 24.04 LTS, Linux Mint 22 | ❌ Not yet | WirePlumber 0.4 and libadwaita 1.5 are too old |
| Debian 12 "bookworm" | ❌ No | libadwaita 1.2 is too old |

The installer checks your versions and tells you if something is missing.

It's built for **GNOME** and looks at home there. It also runs on KDE
Plasma, Cinnamon, Xfce and other desktops, and noise cancelling itself works
on any desktop because it lives inside PipeWire. Requires an x86-64 (Intel or
AMD) computer.

Tested on Ubuntu 26.04 (PipeWire 1.6, WirePlumber 0.5.13, GNOME on Wayland).
Reports from other systems are welcome: open an issue.

## Install

**1. Install the requirements** (one time):

```sh
# Ubuntu / Debian
sudo apt install git python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
# Fedora
sudo dnf install git python3-gobject gtk4 libadwaita
# Arch
sudo pacman -S git python-gobject gtk4 libadwaita
```

**2. Install Sound Panel:**

```sh
git clone https://github.com/DrKamsheh/pipewire-sound-panel
cd pipewire-sound-panel
./install.sh
```

That's it. Open **Sound** from your app launcher. Noise cancelling is already
on for every app. Everything is installed in your home folder; no admin
password is needed for this step.

- With the **Strong** engine too (recommended for noisy places):
  `./install.sh --with-deepfilternet`
- App only, without noise cancelling: `./install.sh --no-noise-cancelling`
- Uninstall: `./uninstall.sh`

## How it works

Sound Panel sets up **noise-cancelling filters inside PipeWire**, the system
that carries all sound on modern Linux desktops. Each filter sits between a
microphone and the apps, so apps only ever receive the cleaned sound:

```
 microphone ──► front mics ──► RNNoise or DeepFilterNet ──► every app
```

Laptops often have a 4-mic array: two mics facing you and two elsewhere.
Linux averages all four; Sound Panel's filter uses only the front pair, which
in our tests sounded clearer, because the rear mics mostly add noise. Headsets
and other mono or stereo mics pass through unchanged.

By default there is **one filter that follows whichever mic is your current
default**, so noise cancelling keeps working when you switch mics or unplug a
headset, and your desktop's microphone list gets just one extra entry.

Want an app that is set to a *specific* mic in its own settings (instead of
"Default") cleaned too? Turn on **Also clean mics apps pick directly** in the
Noise Cancelling tab. It adds a filter for each mic, which also adds one entry
per mic to the desktop's microphone list.

The filters use WirePlumber's
[smart filters](https://pipewire.pages.freedesktop.org/wireplumber/policies/smart_filters.html)
feature. `tests/routing_matrix.py` checks 44 combinations of app type, mic
choice and situation, and confirms each app gets the sound it should.

<details>
<summary>Details for the curious</summary>

- Filters run in PipeWire's own `filter-chain` service, configured in
  `~/.config/pipewire/filter-chain.conf.d/60-sound-panel-rnnoise.conf`
  (generated by `sound_panel/filters.py`; don't edit by hand).
- With per-mic filters on, the general filter is ordered after the per-mic
  ones (`filter.smart.after`): when a mic is unplugged, its filter loses its
  target, and WirePlumber would otherwise chain the general filter onto it
  and record silence.
- Without per-mic filters, Sound Panel turns off WirePlumber's
  `linking.follow-default-target`. With it on, an app that names the current
  default mic is linked to the raw mic, then moved onto the filter, and that
  move fails (WirePlumber 0.5), leaving the app silent. Off, the app keeps the
  mic it asked for. Per-mic mode switches it back on; uninstall restores it.
- Per-mic settings (Strong engine): a small user service (`tuner.py`,
  `sound-panel-tuner.service`) watches the default mic and applies that mic's
  own values from `~/.local/state/sound-panel/settings.json`, e.g. for a
  laptop's built-in mics only (less muffled, a light post-filter):
  `"mic_tuning": {"deepfilter": {"<mic node.name>": {"Attenuation Limit (dB)": 40, "Post Filter Beta": 0.01}}}`.
- Got a new headset? It's cleaned as the default mic right away. With
  per-mic filters on, press **Add new mics** to give it its own filter too.

</details>

## FAQ

**How do I remove background noise from my microphone on Linux?**
Install Sound Panel (above). Noise cancelling is on as soon as it's
installed, for every app. Use the Noise Cancelling tab to make it stronger
or gentler.

**Is this a free Krisp alternative for Linux?**
It solves the same problem, removing background noise from your mic in real
time for every app, for free, offline and open source. It is not affiliated
with Krisp.

**Does it work with Zoom, Google Meet, Teams, Discord, OBS or my browser?**
It works with any app that records through PipeWire, PulseAudio or ALSA,
which covers practically all Linux apps (including those). Leave the app's
microphone setting on "Default" and it gets the cleaned sound. (If an app must
use one specific mic, turn on **Also clean mics apps pick directly**.) If the app has its own noise suppression too, you can usually turn
that off.

**Does it work with Bluetooth headsets?**
Yes. Note that using a Bluetooth headset's *microphone* switches it to a
lower-quality call mode (a Bluetooth limitation). Turning off **Bluetooth
headphones microphone** in Quick switches removes that call mode (and its
"Handsfree" entry in the microphone list), so the headphones always stay in
high-quality sound while you use another mic for your voice.

**Will it slow down my computer or add delay?**
With Standard: about 3% of one processor core while recording and about
10 ms of delay. With Strong: roughly half to two thirds of one core and about
40 ms of delay (fine for calls). Either way, filters only run while an app is
actually using the mic; with nothing recording they use no CPU.

**Does it send my voice anywhere?**
No. Everything runs locally; it works without an internet connection.

**Why is one app always so quiet?**
Linux remembers a separate volume for each app, and sometimes it gets saved
low. Open the Volume tab: low ones are flagged. Play something in that app
and raise its slider; the new level is remembered.

**How do I turn it off or uninstall it?**
Flip the switch in the app to turn noise cancelling off. To remove
everything, run `./uninstall.sh`.

## Troubleshooting tips

- **Your mic picks up far-away noise loudly, or your volume "pumps".**
  Many cheap USB headsets have hardware *Auto Gain Control*. Check with
  `amixer -c <card> contents`, turn it off with
  `amixer -c <card> sset 'Auto Gain Control' off`, then
  `sudo alsactl store` so it stays off when you replug the headset.
- **Bluetooth headphones suddenly sound muffled and mono.** Something used
  their mic, which switches them to call mode. Turn their microphone off in
  Quick switches.
- **A Chromium-based app keeps changing your mic volume.** Start it with
  `--disable-features=WebRtcAllowInputVolumeAdjustment` (Chrome/Electron
  apps) or with the environment variable
  `QTWEBENGINE_CHROMIUM_FLAGS=--disable-features=WebRtcAllowInputVolumeAdjustment`
  (Qt WebEngine apps).
- **Recordings stutter with the Strong engine while a heavy app is open**
  (e.g. a web-based messenger recording a voice note). The noise filter is
  losing CPU to that app. Sound Panel raises the filter's priority
  automatically; for the most reliable result add yourself to the
  `pipewire` group once and reboot: `sudo usermod -aG pipewire $USER`.
- **An app records only silence.** Check "Remembered app volumes" and
  "Apps using the microphone" in the Volume tab. A volume saved at 0 keeps
  an app silent; restart the app after fixing it.
- **No sound from the laptop speakers, but the volume is up and not
  muted.** The sound card's own speaker switch can get stuck off, and no
  volume control shows it. Turn on **Speakers: sound card switch** in Quick
  switches (or run `amixer -c <card> sset Speaker on`).

## Development

```sh
python3 sound_panel/sound.py          # run from the source tree
python3 tests/routing_matrix.py       # routing test (needs 2+ mics; close the app first)
python3 tests/hotplug.py "Headset"    # unplug/replug a headset while apps record
python3 tools/screenshots.py          # regenerate the README screenshots (demo data)
```

Contributions and bug reports are welcome.

## Credits and licenses

Sound Panel is MIT-licensed (see [LICENSE](LICENSE)). It does **not** include
any third-party code or binaries. It uses:

- **[RNNoise](https://github.com/xiph/rnnoise)** by Jean-Marc Valin / Xiph.Org
  (BSD-3-Clause), the noise suppression algorithm.
- **[noise-suppression-for-voice](https://github.com/werman/noise-suppression-for-voice)**
  by werman (GPL-3.0), the plugin that runs RNNoise. `install.sh` downloads
  its official v1.22 release from GitHub, checks its SHA-256 checksum and
  installs it to `~/.local/lib/ladspa/`. It is not redistributed in this
  repository; PipeWire loads it, and it is not linked into Sound Panel.
- **[DeepFilterNet](https://github.com/Rikorose/DeepFilterNet)** by Hendrik
  Schröter (MIT / Apache-2.0), the optional Strong engine. With
  `--with-deepfilternet`, `install.sh` downloads its official v0.5.6 LADSPA
  release from GitHub and checks its SHA-256 checksum. Not redistributed here.
- **PipeWire**, **WirePlumber** (MIT), **GTK 4** and **libadwaita** (LGPL)
  as system dependencies.

Not affiliated with or endorsed by the PipeWire, GNOME, RNNoise, DeepFilterNet or Krisp
projects, or by any app or hardware maker named here. Names are used only to
describe compatibility.

<sub>Keywords: Linux noise cancelling microphone, noise suppression, remove background noise from mic, RNNoise GUI, DeepFilterNet Linux, PipeWire noise cancellation, Ubuntu microphone noise, Fedora mic noise, per-app volume control, Linux volume mixer, Krisp alternative for Linux, Zoom / Discord / Teams background noise on Linux.</sub>
