"""Generates the RNNoise filter-chain config (WirePlumber *smart filters*).

* ``sp_rnnoise_source``: no fixed target. Wraps whatever mic is currently the
  default and follows it (switching mics, unplugging, new devices). Always on.
* Optional, "per-mic" mode: ``sp_rnnoise_source_<id>``, one per known mic
  (``filter.smart.target``), so an app that explicitly picks a mic in its own
  settings is still routed through RNNoise. Off by default because each one
  adds an entry to the desktop's microphone list.

The general filter is ordered after all per-mic ones (``filter.smart.after``):
otherwise, when a mic is unplugged, its orphaned filter has no target either
and WirePlumber would chain the general filter onto it, which records silence.

Run as a script:  python3 filters.py [--restart]
"""
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pwutil as pw  # noqa: E402

KNOWN_MICS = os.path.join(pw.STATE_DIR, 'mics.json')
SETTINGS = os.path.join(pw.STATE_DIR, 'settings.json')


def _settings():
    try:
        with open(SETTINGS) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _set_follow_default(on):
    """WirePlumber's linking.follow-default-target, off in simple mode.

    With it on, a stream that names the current default mic is first linked
    to the raw mic, then moved onto the RNNoise filter, and that move fails
    (WirePlumber 0.5): the app records nothing. Off, such an app just keeps
    the mic it asked for (raw), like any other direct pick in simple mode.
    Per-mic filters catch these apps first, so there it can stay on."""
    if on:
        pw.run(['wpctl', 'settings', '--delete', 'linking.follow-default-target'])
        pw.run(['wpctl', 'settings', 'linking.follow-default-target', 'true'])
    else:
        pw.run(['wpctl', 'settings', '--save', 'linking.follow-default-target', 'false'])


def preferred_mic():
    """node.name of the mic to use whenever it is connected, or None."""
    return _settings().get('preferred_mic') or None


def set_preferred_mic(name):
    st = _settings()
    if name:
        st['preferred_mic'] = name
    else:
        st.pop('preferred_mic', None)
    os.makedirs(pw.STATE_DIR, exist_ok=True)
    with open(SETTINGS, 'w') as f:
        json.dump(st, f, indent=1)


def per_mic_enabled():
    return bool(_settings().get('per_mic', False))


ENGINES = {
    'rnnoise': 'Standard',      # RNNoise
    'deepfilter': 'Strong',     # DeepFilterNet
}


def engine():
    e = _settings().get('engine', 'rnnoise')
    if e == 'deepfilter' and not pw.dfn_installed():
        return 'rnnoise'
    return e if e in ENGINES else 'rnnoise'


def set_engine(name):
    """Switch the noise-cancelling engine, rewrite the config and apply it."""
    st = _settings()
    st['engine'] = name
    os.makedirs(pw.STATE_DIR, exist_ok=True)
    with open(SETTINGS, 'w') as f:
        json.dump(st, f, indent=1)
    write()
    pw.run(['systemctl', '--user', 'restart', 'filter-chain'], timeout=15)


def set_per_mic(on):
    """Switch per-mic filters on/off, rewrite the config and apply it."""
    st = _settings()
    st['per_mic'] = bool(on)
    os.makedirs(pw.STATE_DIR, exist_ok=True)
    with open(SETTINGS, 'w') as f:
        json.dump(st, f, indent=1)
    write()
    pw.run(['systemctl', '--user', 'restart', 'filter-chain'], timeout=15)


def _slug(node_name):
    return hashlib.sha1(node_name.encode()).hexdigest()[:8]


def _clean(text):
    return re.sub(r'["\\\n]', '', text)


def known_mics():
    try:
        with open(KNOWN_MICS) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def current_mics(g=None):
    g = g or pw.Graph()
    return {g.props(n).get('node.name'): g.label(n) for n in g.mics()}


def missing_mics(g=None):
    """Connected mics that have no per-mic filter yet (per-mic mode only)."""
    if not per_mic_enabled():
        return {}
    known = known_mics()
    return {k: v for k, v in current_mics(g).items() if k not in known}


def _module(suffix, label, values, target=None, after=None):
    extra = ''
    if target:
        extra += f'\n        filter.smart.target = {{ node.name = "{target}" }}'
    if after:
        names = ' '.join(f'"{a}"' for a in after)
        extra += f'\n        filter.smart.after = [ {names} ]'
    if engine() == 'deepfilter':
        # Model needs 48 kHz; a 1024-sample buffer avoids dropouts on laptops.
        cleaner = f'''          {{ type   = ladspa
            name   = deepfilter
            plugin = "{pw.DFN_PLUGIN}"
            label  = deep_filter_mono
            control = {{ "Attenuation Limit (dB)" = {pw.DFN_ATTENUATION:.1f} }}
          }}'''
        cleaner_in, cleaner_out = 'deepfilter:Audio In', 'deepfilter:Audio Out'
        latency = '\n        node.latency = "1024/48000"'
    else:
        controls = '\n'.join(f'              "{pw.RN_CONTROLS[k]}" = {values[k]:.1f}'
                             for k in pw.RN_CONTROLS)
        cleaner = f'''          {{ type   = ladspa
            name   = rnnoise
            plugin = "{pw.PLUGIN}"
            label  = noise_suppressor_mono
            control = {{
{controls}
            }}
          }}'''
        cleaner_in, cleaner_out = 'rnnoise:Input', 'rnnoise:Output'
        latency = ''
    return f'''  {{ name = libpipewire-module-filter-chain
    flags = [ nofail ]
    args = {{
      node.description = "{label}"
      media.name       = "{label}"
      filter.graph = {{
        nodes = [
          # Front end: use the front pair (FL+FR) only. Laptop mic arrays put
          # 2 mics facing the user and 2 elsewhere; the rear ones mostly add
          # noise. Ports are linked by position (stream.dont-remix), so a
          # 4-mic array's rear pair is simply not connected.
          {{ type = builtin name = front label = mixer
            control = {{ "Gain 1" = 0.5 "Gain 2" = 0.5 }} }}
{cleaner}
        ]
        links = [ {{ output = "front:Out" input = "{cleaner_in}" }} ]
        inputs  = [ "front:In 1" "front:In 2" ]
        outputs = [ "{cleaner_out}" ]
      }}
      capture.props = {{
        node.name    = "{pw.RN_IN}{suffix}"
        node.passive = true
        # 2 channels, not 4: with a 4-channel input WirePlumber could not
        # re-link the filter from a mono headset back to a 4-mic array after
        # an unplug ("wrong ports"), leaving apps silent.
        audio.channels = 2
        audio.position = [ FL FR ]
        stream.dont-remix = true{latency}
        # Internal: desktops (e.g. GNOME's mic privacy icon) otherwise count
        # this always-present stream as an app recording, and show the mic
        # as in use all the time.
        media.class  = Stream/Input/Audio/Internal
      }}
      playback.props = {{
        node.name         = "{pw.RN_OUT}{suffix}"
        audio.channels    = 1
        audio.position    = [ MONO ]{latency}
        # Must stay Audio/Source: Audio/Source/Internal would hide it from
        # desktop mic lists but makes PulseAudio-API apps fail to record.
        media.class       = Audio/Source
        filter.smart      = true
        filter.smart.name = "{pw.RN_SMART}{suffix}"{extra}
        priority.session  = 1
        priority.driver   = 1
      }}
    }}
  }}
'''


def build(mics, values):
    per_mic = sorted(mics.items(), key=lambda kv: kv[1].lower())
    text = ('# Generated by pipewire-sound-panel (sound_panel/filters.py).\n'
            '# Regenerate instead of editing: the Sound app\'s Noise Cancelling\n'
            '# tab ("Add filters for new mics") or: python3 filters.py --restart\n')
    if engine() == 'deepfilter':
        # Not used by DeepFilterNet; kept so switching back restores them.
        text += '# Standard engine (RNNoise) settings:\n' + ''.join(
            f'#   "{pw.RN_CONTROLS[k]}" = {values[k]:.1f}\n' for k in pw.RN_CONTROLS)
    text += 'context.modules = [\n'
    text += _module('', 'Noise cancelling (automatic, leave unselected)', values,
                    after=[f'{pw.RN_SMART}_{_slug(n)}' for n, _ in per_mic] or None)
    for name, label in per_mic:
        text += _module(f'_{_slug(name)}',
                        f'Noise cancelling · {_clean(label)} (automatic, leave unselected)',
                        values, target=name)
    return text + ']\n'


def write(add_current=True):
    """Write the config (plus per-mic filters for all known and connected
    mics, in per-mic mode). Returns its path."""
    mics = known_mics()
    if add_current:
        mics.update(current_mics())
    values = pw.rn_conf_values()
    os.makedirs(pw.STATE_DIR, exist_ok=True)
    with open(KNOWN_MICS, 'w') as f:
        json.dump(mics, f, indent=1)
    # keep the on/off state: write to whichever file currently exists
    path = pw.RN_CONF_OFF if os.path.exists(pw.RN_CONF_OFF) else pw.RN_CONF
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        f.write(build(mics if per_mic_enabled() else {}, values))
    _set_follow_default(per_mic_enabled())
    os.replace(tmp, path)
    return path


if __name__ == '__main__':
    print('wrote', write())
    if per_mic_enabled():
        for name, label in known_mics().items():
            print(f'  per-mic filter for: {label}  ({name})')
    else:
        print('  one filter that follows the default mic (per-mic filters off)')
    if '--restart' in sys.argv:
        pw.run(['systemctl', '--user', 'restart', 'filter-chain'], timeout=15)
        print('restarted filter-chain')
