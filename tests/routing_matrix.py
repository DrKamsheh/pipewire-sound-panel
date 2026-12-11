#!/usr/bin/env python3
"""Routing matrix: does every kind of recording app end up behind RNNoise,
on the mic it asked for, in every scenario?

Needs Sound Panel installed with noise cancelling, and at least two mics
(e.g. a headset and the built-in mic). Takes ~2 minutes. It changes your
default mic and briefly turns the first mic's device off, then restores both.
Close the Sound app first (it auto-corrects the default mic).

    python3 tests/routing_matrix.py
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.expanduser('~/.local/share/sound-panel'))
sys.path.insert(0, os.path.join(HERE, '..', 'sound_panel'))
import pwutil as pw  # noqa: E402
import filters  # noqa: E402


def graph():
    return pw.Graph()


def per_mic_filter(g, mic_name):
    for n in g.rn_outputs():
        if f'"{mic_name}"' in str(g.props(n).get('filter.smart.target', '')):
            return g.props(n).get('node.name')
    return None


def client(kind, target, tag):
    if kind == 'pipewire':
        cmd = ['pw-record', '-P', f'{{ application.name = "{tag}" }}']
        cmd += (['--target', target] if target else []) + ['/dev/null']
    elif kind == 'pulse':
        cmd = [sys.executable, '-I', os.path.join(HERE, 'pa_record.py'),
               tag, target or '-', '6']
    else:
        cmd = ['arecord', '-q', '-D', 'default', '-f', 'S16_LE', '-r', '48000',
               '-c', '1', '-d', '6', '/dev/null']
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)


def trace(tag, kind):
    """'clean:<mic node>' / 'raw:<mic node>' / 'none' for the test client."""
    g = graph()
    for n in g.of_class('Stream/Input/Audio'):
        p = g.props(n)
        if p.get('application.name') == tag or p.get('media.name') == tag or (
                kind == 'alsa' and str(p.get('node.name')).startswith('alsa_capture')):
            srcs = g.feeds_into(n)
            if not srcs:
                return 'none'
            src = g.props(next(iter(srcs))).get('node.name')
            if not pw.is_rn_out(src):
                return 'raw:' + src
            cap = g.by_name(src.replace(pw.RN_OUT, pw.RN_IN, 1))
            feed = [g.props(x).get('node.name') for x in g.feeds_into(cap or -1)]
            feed = [f for f in feed if not pw.is_rn_out(f)]
            return ('clean:' + feed[0]) if feed else 'none'
    return 'none'


def set_default(name):
    nid = graph().by_name(name)
    if nid is not None:
        pw.set_default(nid)
    time.sleep(1.5)


def main():
    g = graph()
    mics = [g.props(n).get('node.name') for n in g.mics()]
    if not g.rn_outputs():
        sys.exit('Noise cancelling is not running (install Sound Panel first).')
    if len(mics) < 2:
        sys.exit('Need at least two microphones for this test.')
    a = g.default_name('source') if g.default_name('source') in mics else mics[0]
    # mic B must be able to become the default (e.g. a headphone-jack mic
    # with nothing plugged in cannot)
    b = None
    for m in mics:
        if m != a:
            set_default(m)
            if graph().default_name('source') == m:
                b = m
                break
    set_default(a)
    if b is None:
        sys.exit('Need a second microphone that can be the default.')
    short = {m: g.label(g.by_name(m)) for m in mics}
    short[a], short[b] = f'mic A ({short[a]})', f'mic B ({short[b]})'
    rn_b = per_mic_filter(g, b)
    print('mic A =', short[a], '\nmic B =', short[b])
    print('mode:', 'per-mic filters' if filters.per_mic_enabled() else
          'simple (one filter; direct picks of a non-default mic stay raw)')
    results = {'ok': 0, 'bad': 0}
    known = []

    def scenario(title, a_present=True):
        default = graph().default_name('source')
        print(f'\n### {title}  (system default: {short.get(default, default)})')
        picks = [('default', None), ('mic A', a), ('mic B', b),
                 ('RNNoise', pw.RN_OUT)] + ([('RNNoise·B', rn_b)] if rn_b else [])
        for kind in ('pipewire', 'pulse', 'alsa'):
            for pick, target in (picks if kind != 'alsa' else picks[:1]):
                tag = f'sp-test-{kind}-{pick}'
                p = client(kind, target, tag)
                res = 'none'
                for _ in range(10):
                    time.sleep(0.5)
                    res = trace(tag, kind)
                    if res != 'none':
                        break
                p.terminate()
                p.wait()
                if 'FAILED' in (p.stderr.read() or ''):
                    res = 'app failed to start'
                # expected mic: the one picked, else whatever is the default
                want = {a: a, b: b, rn_b: b}.get(target)
                if want == a and not a_present:
                    want = None
                if want is None:  # whatever the system really uses
                    d = graph().default_name('source')
                    want = d if d in short else (a if a_present else b)
                ok = res == 'clean:' + want
                # simple mode (no per-mic filters): an app that explicitly
                # picks a mic other than the default gets that mic raw
                d = graph().default_name('source')
                if (not filters.per_mic_enabled() and target in (a, b)
                        and target != d and target in short
                        and (target != a or a_present)):
                    want = target
                    ok = res == 'raw:' + target
                # simple mode, known WirePlumber issue: a PipeWire-native app
                # that names the *current default* mic gets moved to the
                # filter and that move fails (no sound). Reported, not hidden.
                if (not filters.per_mic_enabled() and kind == 'pipewire'
                        and target == d and res == 'none'):
                    known.append(f'{title}: pipewire picks {pick}')
                    ok = 'known'
                results['ok' if ok is True else 'bad' if not ok else 'known'] = \
                    results.get('ok' if ok is True else 'bad' if not ok else 'known', 0) + 1
                shown = res
                for m, label in short.items():
                    shown = shown.replace(m, label)
                tagtxt = 'OK ' if ok is True else 'KNOWN' if ok else 'BAD'
                print(f"  {tagtxt:5}  {kind:8} picks {pick:10} -> {shown}"
                      + ('' if ok else f'   (expected {short.get(want, want)})'))
                time.sleep(0.4)

    card = None
    try:
        set_default(a)
        scenario('default = mic A')
        set_default(b)
        scenario('default = mic B')
        set_default(pw.RN_OUT)
        scenario('default = RNNoise itself (picked by accident)')
        set_default(a)
        dev = str(graph().props(graph().by_name(a)).get('device.id'))
        card = next((c for c in pw.cards() if str(c.id) == dev), None)
        if card is not None:
            card.set_kinds(set())
            time.sleep(2.5)
            scenario('mic A unplugged (its device switched off)', a_present=False)
    finally:
        if card is not None:
            fresh = next((c for c in pw.cards() if c.key == card.key), None)
            if fresh is not None and fresh.cur_name == 'off':
                state = pw._load_profiles().get(card.key)
                prof = next((x for x in fresh.profiles if x['name'] == state), None)
                if prof:
                    pw.run(['wpctl', 'set-profile', str(fresh.id), str(prof['index'])])
                time.sleep(2.5)
        set_default(a)
    print(f"\n{results['ok']} OK, {results['bad']} BAD, {results.get('known', 0)} KNOWN")
    if known:
        print('KNOWN: in simple mode, a PipeWire-native app that names the current '
              'default mic is left unlinked by WirePlumber (moving it to the filter '
              'fails). Turn on per-mic filters to avoid it:')
        for k in known:
            print('  -', k)
    sys.exit(1 if results['bad'] else 0)


if __name__ == '__main__':
    main()
