#!/usr/bin/env python3
"""Hot-plug test: apps that are recording keep getting noise-cancelled sound
when a USB/headset mic is unplugged and plugged back in.

usage: tests/hotplug.py "<part of the headset card name>"   (e.g. "USB" or "Headset")

Starts a PipeWire, a PulseAudio and an ALSA recorder (2 min each), switches
the headset's card off (= unplug) and back on (= replug) twice, and reports
which mic each app hears. Close the Sound app first.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import routing_matrix as rm  # noqa: E402

pw = rm.pw


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    card = next((c for c in pw.cards() if sys.argv[1] in str(c.key) or sys.argv[1] in c.label), None)
    if card is None or card.cur_name == 'off':
        sys.exit('headset card not found or switched off')
    profile = card.cur_name
    procs = {
        'pipewire': ['pw-record', '-P', '{ application.name = "sp-hotplug-pipewire" }', '/dev/null'],
        'pulse': [sys.executable, '-I', os.path.join(HERE, 'pa_record.py'), 'sp-hotplug-pulse', '-', '120'],
        'alsa': ['arecord', '-q', '-D', 'default', '-f', 'S16_LE', '-r', '48000', '-c', '1',
                 '-d', '120', '/dev/null'],
    }
    procs = {k: subprocess.Popen(c, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for k, c in procs.items()}
    bad = 0
    try:
        for step in ('plugged', 'unplugged', 'replugged', 'unplugged', 'replugged'):
            if step == 'unplugged':
                card.set_kinds(set())
            elif step == 'replugged':
                fresh = next(c for c in pw.cards() if c.key == card.key)
                prof = next(x for x in fresh.profiles if x['name'] == profile)
                pw.run(['wpctl', 'set-profile', str(fresh.id), str(prof['index'])])
            time.sleep(5)
            g = rm.graph()
            default = g.default_name('source')
            line = []
            for k, p in procs.items():
                r = rm.trace(f'sp-hotplug-{k}', k)
                ok = r == 'clean:' + default and p.poll() is None
                bad += not ok
                line.append(f"{k}={'OK' if ok else 'BAD ' + r}")
            print(f'{step:10} default={g.label(g.by_name(default))}: ' + '  '.join(line), flush=True)
    finally:
        for p in procs.values():
            p.terminate()
            p.wait()
        fresh = next(c for c in pw.cards() if c.key == card.key)
        if fresh.cur_name != profile:
            prof = next(x for x in fresh.profiles if x['name'] == profile)
            pw.run(['wpctl', 'set-profile', str(fresh.id), str(prof['index'])])
    print('PASS' if not bad else f'FAIL ({bad})')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
