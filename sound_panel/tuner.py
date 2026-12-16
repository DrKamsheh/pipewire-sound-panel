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


def capture_node(mic):
    """(id of the general filter's capture node, channel count of `mic`)."""
    try:
        objs = json.loads(_out(['pw-dump']) or '[]')
    except json.JSONDecodeError:
        return None, None
    nid = channels = None
    for o in objs:
        props = (o.get('info') or {}).get('props') or {}
        if props.get('node.name') == pw.RN_IN:
            nid = o['id']
        elif props.get('node.name') == mic:
            try:
                channels = int(props.get('audio.channels', 0)) or None
            except ValueError:
                pass
    return nid, channels


def wanted(engine, mic, channels):
    """{"node:control": value} for the filter, for this mic."""
    # Front end (see filters.py): the filter takes FL+FR, linked by position.
    # A mono mic only reaches FL, so use it at full level instead of half.
    mono = channels == 1
    values = {'front:Gain 1': 1.0 if mono else 0.5, 'front:Gain 2': 0.0 if mono else 0.5}
    if engine in ENGINE_CONTROLS:
        node, defaults = ENGINE_CONTROLS[engine]
        tuning = filters._settings().get('mic_tuning', {}).get(engine, {}).get(mic, {})
        values.update({f'{node}:{k}': float(tuning.get(k, v)) for k, v in defaults.items()})
    return values


def apply(node_id, values):
    params = ' '.join(f'"{k}" {v}' for k, v in values.items())
    _out(['pw-cli', 'set-param', str(node_id), 'Props', f'{{ params = [ {params} ] }}'])


# --- keep the noise filter from being starved -----------------------------
# DeepFilterNet does its work in its own worker threads (a new one per
# recording) at normal priority, not in PipeWire's real-time audio thread.
# A busy app (e.g. a web-based messenger encoding a voice note) then takes
# CPU from it and the filter falls behind: stutter. Raise those threads to
# nice -11 like PipeWire's own helpers. Works directly when the user is in the
# "pipewire" group (Ubuntu grants it nice -19); otherwise asks rtkit, but only
# for threads that are actually busy (rtkit caps boosted threads per user).
BOOST_NICE = -11
_cpu_seen = {}
_rtkit_refused = set()


def _thread_cpu(pid, tid):
    try:
        f = open(f'/proc/{pid}/task/{tid}/stat').read().rsplit(')', 1)[1].split()
        return int(f[11]) + int(f[12])          # utime + stime (ticks)
    except (OSError, IndexError, ValueError):
        return None


def boost_filter_threads(pid):
    if not pid or pid == '0':
        return
    try:
        tids = os.listdir(f'/proc/{pid}/task')
    except OSError:
        return
    for tid in tids:
        t = int(tid)
        try:
            if os.getpriority(os.PRIO_PROCESS, t) <= BOOST_NICE:
                continue
        except OSError:
            continue
        try:
            os.setpriority(os.PRIO_PROCESS, t, BOOST_NICE)
            continue
        except PermissionError:
            pass
        cpu = _thread_cpu(pid, t)
        busy = cpu is not None and cpu - _cpu_seen.get(t, cpu) >= 20   # >=10% over 2 s
        _cpu_seen[t] = cpu
        if busy and t not in _rtkit_refused:
            r = subprocess.run(
                ['busctl', '--system', 'call', '--', 'org.freedesktop.RealtimeKit1',
                 '/org/freedesktop/RealtimeKit1', 'org.freedesktop.RealtimeKit1',
                 'MakeThreadHighPriorityWithPID', 'tti', str(pid), str(t), str(BOOST_NICE)],
                capture_output=True, text=True, timeout=5)
            if r.returncode != 0:
                _rtkit_refused.add(t)
            print(f'rtkit boost thread {t}: {"ok" if r.returncode == 0 else r.stderr.strip()}',
                  flush=True)


def main():
    last = None
    reapply_at = 0.0   # a just-(re)started filter may reset its controls once
    while True:
        engine = filters.engine()
        if pw.rn_enabled():
            state = (engine, default_mic(), filter_chain_pid(),
                     os.path.getmtime(filters.SETTINGS) if os.path.exists(filters.SETTINGS) else 0)
            if (state != last or (reapply_at and time.time() >= reapply_at)) and state[1]:
                nid, channels = capture_node(state[1])
                if nid is not None:
                    values = wanted(engine, state[1], channels)
                    apply(nid, values)
                    print(f'{state[1]}: {values}', flush=True)
                    if last is None or state[2] != last[2]:
                        reapply_at = time.time() + 5     # filter (re)started
                    elif reapply_at and time.time() >= reapply_at:
                        reapply_at = 0.0
                    last = state
        else:
            last = None
        # the filter's own entry must never be the default mic (it would have
        # no real mic to clean); undo it whoever selected it
        if pw.is_rn_out(default_mic() or ''):
            if pw.fix_default_mic(pw.Graph()):
                print('default mic was the filter entry; switched to', default_mic(), flush=True)
        # "Always use this mic when connected": switch back to it whenever
        # it is present and something else became the default
        pref = filters.preferred_mic()
        if pref and default_mic() != pref:
            g = pw.Graph()
            nid = g.by_name(pref)
            if nid is not None and nid in g.mics():
                pw.set_default(nid)
                print('preferred mic is connected; switched to', pref, flush=True)
        if filters.engine() == 'deepfilter':
            boost_filter_threads(filter_chain_pid())
        time.sleep(2)


if __name__ == '__main__':
    main()
