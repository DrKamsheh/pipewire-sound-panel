"""Helpers around the PipeWire command-line tools (pw-dump, pw-cli, wpctl).

Shared by mixer.py (Volume tab), noise.py (Noise Cancelling tab) and
filters.py (config generator).
"""
import json
import math
import os
import re
import subprocess
import threading
import time

STATE_FILE = os.path.expanduser('~/.local/state/wireplumber/stream-properties')
RN_CONF = os.path.expanduser(
    '~/.config/pipewire/filter-chain.conf.d/60-sound-panel-rnnoise.conf')
RN_CONF_OFF = RN_CONF + '.disabled'
PLUGIN = os.path.expanduser('~/.local/lib/ladspa/librnnoise_ladspa.so')
# Optional "Strong" engine (install.sh --with-deepfilternet).
DFN_PLUGIN = os.path.expanduser('~/.local/lib/ladspa/libdeep_filter_ladspa.so')
DFN_ATTENUATION = 99.0   # 100 would mean "pass through unchanged"


def dfn_installed():
    return os.path.exists(DFN_PLUGIN)
STATE_DIR = os.path.expanduser('~/.local/state/sound-panel')
# Node names. The general filter has no suffix; per-mic filters add "_<id>".
RN_IN = 'sp_rnnoise_capture'   # filter's capture side (eats the real mic)
RN_OUT = 'sp_rnnoise_source'   # filter's source side (what apps record)
RN_SMART = 'sp_rnnoise'        # filter.smart.name
PANEL_TAG = 'sound-panel'      # application.name of our own helper streams
HERE = os.path.dirname(os.path.abspath(__file__))


def is_rn_out(name):
    return str(name or '').startswith(RN_OUT)


def is_rn_in(name):
    return str(name or '').startswith(RN_IN)

RN_CONTROLS = {
    'threshold': 'VAD Threshold (%)',
    'grace': 'VAD Grace Period (ms)',
    'retro': 'Retroactive VAD Grace (ms)',
}
RN_DEFAULTS = {'threshold': 40.0, 'grace': 200.0, 'retro': 0.0}


def run(args, timeout=5):
    try:
        return subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''


def spawn(args):
    """Start a helper without waiting for it."""
    try:
        return subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except OSError:
        return None


def lin_to_pct(lin):
    """PipeWire linear gain -> the cubic percentage GNOME/wpctl show."""
    return round(100 * max(lin, 0.0) ** (1 / 3))


def pct_to_lin(pct):
    return (max(pct, 0) / 100) ** 3


# Names audio libraries give when the app sets none, e.g. Handy shows up as
# "cpal-pulseaudio-<pid>". For these, look the process up instead.
GENERIC_APP_NAME = re.compile(
    r'^(cpal-pulseaudio-\d+|ALSA plug-in \[.*\]|PipeWire ALSA \[.*\])$')
_desktop_cache = {}


def desktop_app(pid):
    """(name, icon) of the installed app running as `pid`, or None."""
    try:
        pid = int(pid)
        with open(f'/proc/{pid}/comm') as f:
            names = {f.read().strip(),
                     os.path.basename(os.readlink(f'/proc/{pid}/exe'))}
    except (TypeError, ValueError, OSError):
        return None
    key = frozenset(names)
    if key not in _desktop_cache:
        _desktop_cache[key] = None
        try:
            from gi.repository import Gio
            for a in Gio.AppInfo.get_all():
                if os.path.basename(a.get_executable() or '') in names:
                    icon = a.get_icon()
                    _desktop_cache[key] = (a.get_display_name(),
                                           icon.to_string() if icon else None)
                    break
        except ImportError:
            pass
    return _desktop_cache[key]


class Graph:
    """One snapshot of the PipeWire graph from pw-dump."""

    def __init__(self):
        try:
            objs = json.loads(run(['pw-dump']) or '[]')
        except json.JSONDecodeError:
            objs = []
        self.nodes, self.links, self.defaults = {}, set(), {}
        for o in objs:
            t = o.get('type', '')
            info = o.get('info') or {}
            if t.endswith(':Node'):
                self.nodes[o['id']] = o
            elif t.endswith(':Link'):
                self.links.add((info.get('output-node-id'),
                                info.get('input-node-id')))
            elif (t.endswith(':Metadata')
                  and (o.get('props') or {}).get('metadata.name') == 'default'):
                for m in o.get('metadata') or []:
                    v = m.get('value')
                    if isinstance(v, dict):
                        self.defaults[m.get('key')] = v.get('name')

    # --- lookup -----------------------------------------------------------
    def props(self, nid):
        return (self.nodes.get(nid, {}).get('info') or {}).get('props') or {}

    def by_name(self, name):
        for nid in self.nodes:
            if self.props(nid).get('node.name') == name:
                return nid
        return None

    def of_class(self, cls):
        return [n for n in self.nodes if self.props(n).get('media.class') == cls]

    def feeds_into(self, nid):
        return {o for o, i in self.links if i == nid}

    def feeds_from(self, nid):
        return {i for o, i in self.links if o == nid}

    def label(self, nid):
        p = self.props(nid)
        name = (p.get('node.description') or p.get('node.nick')
                or p.get('node.name') or f'#{nid}')
        # Built-in chips have long names, e.g. "500 Series Chipset Family HD
        # Audio Speaker" -> "Built-in speaker"
        short = re.sub(r'^.*\bHD Audio( Controller)?\s+', '', name)
        if short != name and short:
            short = re.sub(r'^HDMI / DisplayPort (\d) Output$', r'HDMI/DisplayPort \1', short)
            name = short if short.startswith('HDMI') else \
                'Built-in ' + short.lower()
        return re.sub(r' (Analog Stereo|Mono|Analog Mono)$', '', name)

    def app_name(self, nid):
        p = self.props(nid)
        name = (p.get('application.name') or p.get('node.description')
                or p.get('media.name') or p.get('node.name') or f'#{nid}')
        if GENERIC_APP_NAME.match(name):
            found = desktop_app(p.get('application.process.id'))
            if found:
                return found[0]
        return name

    def app_icon(self, nid):
        p = self.props(nid)
        icon = p.get('application.icon-name')
        if not icon and GENERIC_APP_NAME.match(p.get('application.name') or ''):
            found = desktop_app(p.get('application.process.id'))
            icon = found and found[1]
        return icon

    def is_own(self, nid):
        return self.props(nid).get('application.name') == PANEL_TAG

    # --- devices ------------------------------------------------------------
    def is_device(self, nid):
        """Real hardware, incl. Bluetooth (which sits behind a loopback that
        has a device.id). Filters such as RNNoise have neither."""
        p = self.props(nid)
        return not is_rn_out(p.get('node.name')) and (
            not p.get('node.link-group') or p.get('device.id') is not None)

    def rn_outputs(self):
        return {n for n in self.nodes if is_rn_out(self.props(n).get('node.name'))}

    def rn_inputs(self):
        return {n for n in self.nodes if is_rn_in(self.props(n).get('node.name'))}

    def sinks(self):
        return [n for n in self.of_class('Audio/Sink') if self.is_device(n)]

    def mics(self):
        """Real microphones: no monitors, no filters, no internal nodes."""
        return [n for n in self.of_class('Audio/Source') if self.is_device(n)]

    def default_name(self, kind):
        return self.defaults.get(f'default.audio.{kind}')

    # --- app streams --------------------------------------------------------
    def playing(self):
        return [n for n in self.of_class('Stream/Output/Audio')
                if not self.is_own(n) and not self.props(n).get('node.link-group')]

    def recording(self):
        """Apps recording a mic. Leaves out level meters (e.g. GNOME
        Settings' peak detectors) and streams that capture a speaker."""
        def listens_only(n):
            p = self.props(n)
            if str(p.get('stream.monitor')).lower() == 'true' or \
                    str(p.get('stream.capture.sink')).lower() == 'true':
                return True
            srcs = self.feeds_into(n)
            return bool(srcs) and all(
                self.props(s).get('media.class') == 'Audio/Sink' for s in srcs)
        return [n for n in self.of_class('Stream/Input/Audio')
                if not self.is_own(n) and not self.props(n).get('node.link-group')
                and not listens_only(n)]

    def stream_volume(self, nid):
        """(percent, muted, n_channels) as an app's own volume."""
        params = ((self.nodes.get(nid, {}).get('info') or {})
                  .get('params') or {}).get('Props') or []
        for p in params:
            if 'channelVolumes' in p:
                ch = p.get('channelVolumes') or [1.0]
                lin = p.get('volume', 1.0) * max(ch)
                return lin_to_pct(lin), bool(p.get('mute')), len(ch)
        return 100, False, 2

    # --- noise filter -------------------------------------------------------
    def rn_values(self):
        nid = self.by_name(RN_IN)
        params = ((self.nodes.get(nid, {}).get('info') or {})
                  .get('params') or {}).get('Props') or []
        out = {}
        for p in params:
            lst = p.get('params')
            if isinstance(lst, list):
                for k, v in zip(lst[::2], lst[1::2]):
                    for key, label in RN_CONTROLS.items():
                        if k == 'rnnoise:' + label:
                            out[key] = float(v)
        return out


# --- volume / device actions --------------------------------------------------
def set_stream_volume(nid, pct, n_ch):
    lin = pct_to_lin(pct)
    chans = ', '.join(f'{lin:.6f}' for _ in range(max(n_ch, 1)))
    run(['pw-cli', 'set-param', str(nid), 'Props',
         f'{{ volume = 1.0, channelVolumes = [ {chans} ] }}'])


def device_volume(nid):
    out = run(['wpctl', 'get-volume', str(nid)])
    m = re.search(r'Volume:\s*([\d.]+)', out)
    return (round(float(m.group(1)) * 100) if m else 0), 'MUTED' in out


def set_device_volume(nid, pct):
    run(['wpctl', 'set-volume', str(nid), f'{pct / 100:.2f}'])


def toggle_mute(nid):
    run(['wpctl', 'set-mute', str(nid), 'toggle'])


def set_mute(nid, muted):
    run(['wpctl', 'set-mute', str(nid), '1' if muted else '0'])


def set_default(nid):
    run(['wpctl', 'set-default', str(nid)])


# --- remembered app volumes ----------------------------------------------------
def _unescape(s):
    return (s.replace('\\s', ' ').replace('\\o', '[').replace('\\c', ']')
            .replace('\\e', '='))


def saved_volumes():
    """Volumes WirePlumber restores when an app starts playing."""
    out = []
    try:
        with open(STATE_FILE) as f:
            lines = f.read().splitlines()
    except OSError:
        return out
    for line in lines:
        if not line.startswith('Output/Audio:'):
            continue
        key, sep, js = line.partition('={')
        if not sep:
            continue
        try:
            d = json.loads('{' + js)
        except json.JSONDecodeError:
            continue
        _, kind, name = (key.split(':', 2) + ['', ''])[:3]
        name = _unescape(name)
        if not name:
            continue
        ch = d.get('channelVolumes') or [1.0]
        lin = d.get('volume', 1.0) * max(ch)
        out.append({'kind': 'type' if kind == 'media.role' else 'app',
                    'name': name, 'pct': lin_to_pct(lin),
                    'muted': bool(d.get('mute'))})
    out.sort(key=lambda e: (e['pct'], e['name'].lower()))
    return out


# --- noise filter config -------------------------------------------------------
def rn_enabled():
    return os.path.exists(RN_CONF)


def rn_installed():
    return os.path.exists(RN_CONF) or os.path.exists(RN_CONF_OFF)


def rn_conf_values():
    path = RN_CONF if os.path.exists(RN_CONF) else RN_CONF_OFF
    out = dict(RN_DEFAULTS)
    try:
        text = open(path).read()
    except OSError:
        return out
    for key, label in RN_CONTROLS.items():
        m = re.search(re.escape(f'"{label}"') + r'\s*=\s*([\d.]+)', text)
        if m:
            out[key] = float(m.group(1))
    return out


def rn_save(values):
    """Persist control values into the config file (survives reboot)."""
    path = RN_CONF if os.path.exists(RN_CONF) else RN_CONF_OFF
    try:
        text = open(path).read()
    except OSError:
        return
    for key, value in values.items():
        label = RN_CONTROLS[key]
        text = re.sub(re.escape(f'"{label}"') + r'(\s*=\s*)[\d.]+',
                      lambda m: f'"{label}"{m.group(1)}{value:.1f}', text)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        f.write(text)
    os.replace(tmp, path)


def rn_set_live(key, value):
    """Apply a control to every RNNoise filter at once (no restart)."""
    label = RN_CONTROLS[key]
    for nid in Graph().rn_inputs():
        run(['pw-cli', 'set-param', str(nid), 'Props',
             f'{{ params = [ "rnnoise:{label}" {value:.1f} ] }}'])


def rn_set_enabled(on):
    if on and os.path.exists(RN_CONF_OFF):
        os.replace(RN_CONF_OFF, RN_CONF)
    elif not on and os.path.exists(RN_CONF):
        os.replace(RN_CONF, RN_CONF_OFF)
    run(['systemctl', '--user', 'restart', 'filter-chain'], timeout=15)


# --- live level meter ------------------------------------------------------------
class LevelMeter:
    """Records a node at 16 kHz mono and keeps its current level in dBFS."""

    RATE, CHUNK = 16000, 320  # 20 ms

    def __init__(self, target, capture_sink=False):
        """`capture_sink`: `target` is an output; measure what it plays."""
        self.target, self.db, self.proc = target, -90.0, None
        self.capture_sink = capture_sink
        self._stop = False
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        try:
            self.proc = subprocess.Popen(
                ['pw-cat', '--record', '--raw', '--target', self.target,
                 '--rate', str(self.RATE), '--channels', '1', '--format', 's16',
                 '--latency', '20ms', '-P',
                 f'{{ application.name = "{PANEL_TAG}" node.dont-reconnect = true'
                 + (' stream.capture.sink = true' if self.capture_sink else '')
                 + ' }',
                 '-'],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            return
        import array
        n = self.CHUNK * 2
        while not self._stop:
            buf = self.proc.stdout.read(n)
            if not buf:
                break
            a = array.array('h', buf[:len(buf) // 2 * 2])
            if not a:
                continue
            rms = math.sqrt(sum(x * x for x in a) / len(a))
            db = 20 * math.log10(max(rms, 1) / 32768)
            # fast attack, slower release, like a real meter
            self.db = db if db > self.db else self.db * 0.85 + db * 0.15

    def stop(self):
        self._stop = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


# --- quick switches: turn device input/output off and on -----------------------
PROFILE_STATE = os.path.join(STATE_DIR, 'profiles.json')
BT_MIC_SETTING = 'bluetooth.autoswitch-to-headset-profile'
SINK, SOURCE = 'Audio/Sink', 'Audio/Source'


class Card:
    """An audio device (sound card / headset) and the profiles it offers."""

    def __init__(self, obj, live=frozenset()):
        info = obj.get('info') or {}
        # Kinds of nodes (SINK/SOURCE) this card has right now. Some cards
        # report the "off" profile while their speakers and mics work.
        self.live = set(live)
        p, par = info.get('props') or {}, info.get('params') or {}
        self.id = obj['id']
        self.key = p.get('device.name') or str(self.id)
        self.alsa_card = p.get('api.alsa.card')
        self.bt = p.get('device.api') == 'bluez5'
        self.address = p.get('api.bluez5.address')
        desc = p.get('device.description') or p.get('device.name') or f'#{self.id}'
        if re.search(r'\bHD Audio\b', desc) and p.get('device.bus') == 'pci':
            desc = 'Built-in audio'
        elif re.fullmatch(r'HDA (NVidia|ATI HDMI|Intel HDMI)', desc):
            desc = 'HDMI (' + desc.split(' ', 1)[1] + ')'
        self.label = desc
        self.profiles = []
        for e in par.get('EnumProfile') or []:
            kinds = {c[0] for c in (e.get('classes') or [])[1:]
                     if isinstance(c, list) and c}
            self.profiles.append({'index': e.get('index'), 'name': e.get('name'),
                                  'prio': e.get('priority', 0),
                                  'avail': e.get('available'), 'kinds': kinds})
        cur = (par.get('Profile') or [{}])[0]
        self.cur_name = cur.get('name')
        self.cur = next((x for x in self.profiles if x['name'] == self.cur_name),
                        {'name': self.cur_name, 'kinds': set()})

    def usable(self):
        return [x for x in self.profiles if x['name'] not in ('off', 'pro-audio')
                and x['avail'] != 'no']

    def switches(self):
        """Which toggles make sense: 'out', 'in' or 'both', with their state."""
        use = self.usable()
        if not use:
            return []
        on = self.cur_name not in (None, 'off')
        if self.bt:
            return [('out', on)]
        kinds = self.cur['kinds'] if on else self.live
        on = on or bool(self.live)
        sets = {frozenset(x['kinds']) for x in use}
        if ({frozenset({SINK})} | {frozenset({SOURCE})}) <= sets:
            return [('out', SINK in kinds), ('in', SOURCE in kinds)]
        if all(s == frozenset({SINK}) for s in sets):
            return [('out', on)]
        return [('both', on)]

    def set_kinds(self, want):
        """Switch to the best profile providing exactly `want` kinds."""
        state = _load_profiles()
        if self.cur_name not in (None, 'off') and (
                self.bt or not want or not self.cur['kinds'] <= set(want)):
            state[self.key] = self.cur_name  # remember what to go back to
            _save_profiles(state)
        if not want:
            target = next((x for x in self.profiles if x['name'] == 'off'), None)
        else:
            remembered = set((state.get(self.key) or '').split('+'))
            cands = [x for x in self.usable()
                     if (self.bt or x['kinds'] == set(want))]
            target = max(cands, default=None, key=lambda x: (
                x['name'] == state.get(self.key) and self.bt,
                self.bt and x['name'].startswith('a2dp'),
                len(set(x['name'].split('+')) & remembered), x['prio']))
        if target is not None:
            run(['wpctl', 'set-profile', str(self.id), str(target['index'])])


def _load_profiles():
    try:
        with open(PROFILE_STATE) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _save_profiles(state):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(PROFILE_STATE, 'w') as f:
        json.dump(state, f, indent=1)


def cards():
    try:
        objs = json.loads(run(['pw-dump']) or '[]')
    except json.JSONDecodeError:
        return []
    live = {}
    for o in objs:
        p = (o.get('info') or {}).get('props') or {}
        if o.get('type', '').endswith(':Node') and p.get('device.id') is not None \
                and p.get('media.class') in (SINK, SOURCE):
            live.setdefault(int(p['device.id']), set()).add(p['media.class'])
    out = [Card(o, live.get(o['id'], ())) for o in objs
           if o.get('type', '').endswith(':Device')
           and ((o.get('info') or {}).get('props') or {}).get('media.class')
           == 'Audio/Device']
    return [c for c in out if c.switches()]


# The sound card's own "Speaker" switch (ALSA mixer). It sits below PipeWire:
# when it is off the speakers are silent although the system volume looks
# normal and unmuted, and no PipeWire tool shows it.
HW_SPEAKER = 'Speaker'
HW_SPEAKER_ON_PCT = 80  # volume used when switching on a control left at 0


class SpeakerSwitch:
    def __init__(self, index, name, on, pct, label=None):
        self.index, self.name, self.on, self.pct = index, name, on, pct
        self.label = label or name
        self.key = f'hwspk:{name}'

    def set(self, on):
        args = ['amixer', '-c', str(self.index), 'sset', HW_SPEAKER,
                'on' if on else 'off']
        if on and self.pct == 0:
            args.append(f'{HW_SPEAKER_ON_PCT}%')
        run(args)


def speaker_switches(known_cards=None):
    """Cards with an ALSA 'Speaker' playback switch, and whether it is on.

    With `known_cards` (from cards()), use their names, and leave out cards
    whose output is off (the switch can't matter there)."""
    by_alsa = {str(c.alsa_card): c for c in known_cards or []
               if c.alsa_card is not None}
    try:
        with open('/proc/asound/cards') as f:
            listing = f.read()
    except OSError:
        return []
    out = []
    for m in re.finditer(r'^\s*(\d+)\s+\[(\S+)\s*\]', listing, re.M):
        info = run(['amixer', '-c', m.group(1), 'sget', HW_SPEAKER])
        states = re.findall(r'\[(on|off)\]', info)
        if 'pswitch' not in info or not states:
            continue
        pcts = [int(p) for p in re.findall(r'\[(\d+)%\]', info)]
        card = by_alsa.get(m.group(1))
        if card is not None and SINK not in card.live:
            continue
        out.append(SpeakerSwitch(int(m.group(1)), m.group(2),
                                 'on' in states, max(pcts, default=0),
                                 card.label if card is not None else None))
    return out


BT_ROLES_CONF = os.path.expanduser(
    '~/.config/wireplumber/wireplumber.conf.d/60-sound-panel-bluetooth.conf')
BT_ROLES_NO_CALLS = '''# Written by Sound Panel ("Bluetooth microphone" switch off).
# Leaves out the phone-call roles (hfp_*, hsp_*), so Bluetooth headphones
# never drop into low-quality call mode and don't show up as a microphone.
# Delete this file (or switch the mic back on in the app) to undo.
monitor.bluez.properties = {
  bluez5.roles = [ a2dp_sink a2dp_source bap_sink bap_source bap_bcast_sink bap_bcast_source ]
}
'''


def bt_mics_enabled():
    return not os.path.exists(BT_ROLES_CONF)


def set_bt_mics(on):
    """Off: Bluetooth headsets offer no mic and no call mode at all, so they
    stay in high-quality sound and don't clutter the desktop's mic list.

    Changes WirePlumber's Bluetooth roles, which needs a WirePlumber restart
    (about a second without sound); connected headsets are then reconnected
    so the change applies to them right away."""
    run(['wpctl', 'settings', '--save', BT_MIC_SETTING, 'true' if on else 'false'])
    if on:
        if os.path.exists(BT_ROLES_CONF):
            os.remove(BT_ROLES_CONF)
    else:
        os.makedirs(os.path.dirname(BT_ROLES_CONF), exist_ok=True)
        with open(BT_ROLES_CONF, 'w') as f:
            f.write(BT_ROLES_NO_CALLS)
    headsets = [c.address for c in cards() if c.bt and c.address]
    run(['systemctl', '--user', 'restart', 'wireplumber'], timeout=20)
    time.sleep(3)
    for address in headsets:
        run(['bluetoothctl', 'disconnect', address], timeout=10)
        time.sleep(2)
        run(['bluetoothctl', 'connect', address], timeout=20)


def fix_default_mic(g):
    """RNNoise must wrap a real mic; if it became the default itself, undo that."""
    if not is_rn_out(g.default_name('source')):
        return False
    real = [m for m in g.mics() if not g.props(m).get('node.link-group')]
    # prefer the user's earlier choices, in WirePlumber's saved order
    order = []
    try:
        with open(os.path.expanduser('~/.local/state/wireplumber/default-nodes')) as f:
            for line in f:
                key, _, val = line.strip().partition('=')
                if key.startswith('default.configured.audio.source'):
                    order.append(val)
    except OSError:
        pass
    by_name = {g.props(m).get('node.name'): m for m in real}
    preferred = [by_name[n] for n in order if n in by_name]
    feeding = [s for s in g.feeds_into(g.by_name(RN_IN) or -1) if g.is_device(s)]
    mics = preferred or feeding or real
    if mics:
        set_default(mics[0])
        return True
    return False
