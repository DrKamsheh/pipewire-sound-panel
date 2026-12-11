#!/usr/bin/env python3
"""Per-microphone noise-cancelling settings (runs as a small user service).

One filter follows whichever mic is the default, so a fixed setting would
apply to every mic. This helper watches the default mic and sets the filter's
controls to that mic's own values, from ~/.local/state/sound-panel/settings.json:

    "mic_tuning": {
      "deepfilter": {
        "<mic node.name>": { "Post Filter Beta": 0.01, "Attenuation Limit (dB)": 40 }
      }
    }

Controls not listed for a mic go back to the engine default. Polls every 2 s
(two tiny wpctl/systemctl calls); does nothing when nothing changed.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filters  # noqa: E402
import pwutil as pw  # noqa: E402

# engine -> (graph node name, {control: default})
ENGINE_CONTROLS = {
    'deepfilter': ('deepfilter', {'Post Filter Beta': 0.0,
                                  'Attenuation Limit (dB)': pw.DFN_ATTENUATION}),
}


def _out(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''


def default_mic():
    for line in _out(['wpctl', 'inspect', '@DEFAULT_AUDIO_SOURCE@']).splitlines():
        if 'node.name = ' in line:
            return line.split('=', 1)[1].strip().strip('"')
    return None


def filter_chain_pid():
    return _out(['systemctl', '--user', 'show', '-p', 'MainPID', '--value',
                 'filter-chain']).strip()


def capture_node():
    """id of the general (default-following) filter's capture node."""
    try:
        objs = json.loads(_out(['pw-dump']) or '[]')
    except json.JSONDecodeError:
        return None
    for o in objs:
        props = (o.get('info') or {}).get('props') or {}
        if props.get('node.name') == pw.RN_IN:
            return o['id']
    return None


def wanted(engine, mic):
    node, defaults = ENGINE_CONTROLS[engine]
    tuning = filters._settings().get('mic_tuning', {}).get(engine, {}).get(mic, {})
    return node, {k: float(tuning.get(k, v)) for k, v in defaults.items()}


def apply(node_id, node, values):
    params = ' '.join(f'"{node}:{k}" {v}' for k, v in values.items())
    _out(['pw-cli', 'set-param', str(node_id), 'Props', f'{{ params = [ {params} ] }}'])


def main():
    last = None
    reapply_at = 0.0   # a just-(re)started filter may reset its controls once
    while True:
        engine = filters.engine()
        if engine in ENGINE_CONTROLS and pw.rn_enabled():
            state = (engine, default_mic(), filter_chain_pid(),
                     os.path.getmtime(filters.SETTINGS) if os.path.exists(filters.SETTINGS) else 0)
            if (state != last or (reapply_at and time.time() >= reapply_at)) and state[1]:
                nid = capture_node()
                if nid is not None:
                    node, values = wanted(engine, state[1])
                    apply(nid, node, values)
                    print(f'{state[1]}: {values}', flush=True)
                    if last is None or state[2] != last[2]:
                        reapply_at = time.time() + 5     # filter (re)started
                    elif reapply_at and time.time() >= reapply_at:
                        reapply_at = 0.0
                    last = state
        else:
            last = None
        time.sleep(2)


if __name__ == '__main__':
    main()
