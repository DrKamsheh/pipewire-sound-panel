#!/usr/bin/env python3
"""Renders README screenshots of the real app, fed with made-up demo devices.

Nothing touches your audio system: every PipeWire command the app would run
is answered with fake data, so the images never show your own devices/apps.

    python3 tools/screenshots.py            -> docs/screenshots/*.png
"""
import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
sys.path.insert(0, os.path.join(ROOT, 'sound_panel'))
OUT = os.path.join(ROOT, 'docs', 'screenshots')

import gi  # noqa: E402
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Graphene', '1.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Adw, Gdk, GLib, Graphene, Gtk  # noqa: E402

import pwutil as pw  # noqa: E402

# --- a made-up PipeWire graph ------------------------------------------------
_objs, _links = [], []


def node(nid, name, cls, desc=None, **props):
    p = {'node.name': name, 'media.class': cls}
    if desc:
        p['node.description'] = desc
    p.update(props)
    params = props.pop('_params', None)
    p.pop('_params', None)
    o = {'id': nid, 'type': 'PipeWire:Interface:Node',
         'info': {'props': p, 'params': {'Props': params or []}}}
    _objs.append(o)
    return nid


def link(a, b):
    _links.append({'id': 1000 + len(_links), 'type': 'PipeWire:Interface:Link',
                   'info': {'output-node-id': a, 'input-node-id': b}})


def device(did, name, desc, profiles, current, bt=False, bus='usb'):
    enum = []
    for i, (pname, kinds, prio) in enumerate(profiles):
        enum.append({'index': i, 'name': pname, 'priority': prio, 'available': 'yes',
                     'classes': [len(kinds)] + [[k, 1] for k in kinds]})
    cur = next(e for e in enum if e['name'] == current)
    p = {'device.name': name, 'device.description': desc, 'media.class': 'Audio/Device',
         'device.bus': bus, 'device.api': 'bluez5' if bt else 'alsa'}
    if bt:
        p['api.bluez5.address'] = '00:00:00:00:00:00'
    _objs.append({'id': did, 'type': 'PipeWire:Interface:Device',
                  'info': {'props': p, 'params': {'EnumProfile': enum, 'Profile': [cur]}}})


S, M = 'Audio/Sink', 'Audio/Source'
device(1, 'alsa_card.pci-demo', 'HD Audio', [('off', [], 0), ('HiFi', [S, M], 100)],
       'HiFi', bus='pci')
device(2, 'alsa_card.usb-demo-headset', 'USB Headset',
       [('off', [], 0), ('output:analog-stereo+input:mono', [S, M], 60),
        ('output:analog-stereo', [S], 50), ('input:mono', [M], 1)],
       'output:analog-stereo+input:mono')
device(3, 'bluez_card.demo', 'Bluetooth Headphones',
       [('off', [], 0), ('a2dp-sink', [S], 10), ('headset-head-unit', [S], 3)],
       'a2dp-sink', bt=True)

spk = node(10, 'alsa_output.demo.speaker', S, 'HD Audio Speaker', **{'device.id': 1})
hs_out = node(11, 'alsa_output.demo.headset', S, 'USB Headset Analog Stereo', **{'device.id': 2})
bt_out = node(12, 'bluez_output.demo', S, 'Bluetooth Headphones',
              **{'device.id': 3, 'node.link-group': 'bt'})
lap_mic = node(20, 'alsa_input.demo.dmic', M, 'HD Audio Digital Microphone', **{'device.id': 1})
hs_mic = node(21, 'alsa_input.demo.headset', M, 'USB Headset Mono', **{'device.id': 2})

RN = [{'params': ['rnnoise:VAD Threshold (%)', 40.0, 'rnnoise:VAD Grace Period (ms)', 200.0,
                  'rnnoise:Retroactive VAD Grace (ms)', 0.0]}]
rn_in = node(30, pw.RN_IN, 'Stream/Input/Audio', **{'node.link-group': 'rn', '_params': RN})
rn_out = node(31, pw.RN_OUT, M, 'RNNoise (automatic, leave unselected)',
              **{'node.link-group': 'rn'})
rn_in_hs = node(32, pw.RN_IN + '_a1', 'Stream/Input/Audio',
                **{'node.link-group': 'rn1', '_params': RN})
rn_out_hs = node(33, pw.RN_OUT + '_a1', M, 'RNNoise · USB Headset',
                 **{'node.link-group': 'rn1',
                    'filter.smart.target': '{ node.name = "alsa_input.demo.headset" }'})
rn_in_lap = node(34, pw.RN_IN + '_b2', 'Stream/Input/Audio',
                 **{'node.link-group': 'rn2', '_params': RN})
rn_out_lap = node(35, pw.RN_OUT + '_b2', M, 'RNNoise · Built-in mic', **{'node.link-group': 'rn2'})


def vol(v, ch=2, mute=False):
    return [{'volume': 1.0, 'mute': mute, 'channelVolumes': [v] * ch}]


browser = node(40, 'demo.browser', 'Stream/Output/Audio', **{
    'application.name': 'Web Browser', 'application.icon-name': 'web-browser',
    '_params': vol(1.0)})
music = node(41, 'demo.music', 'Stream/Output/Audio', **{
    'application.name': 'Music Player', 'application.icon-name': 'audio-x-generic',
    '_params': vol(0.09)})
call = node(42, 'demo.call', 'Stream/Input/Audio', **{
    'application.name': 'Video Call', 'application.icon-name': 'camera-web'})
notes = node(43, 'demo.notes', 'Stream/Input/Audio', **{
    'application.name': 'Voice Notes', 'application.icon-name': 'audio-input-microphone'})
for a, b in ((browser, bt_out), (music, bt_out), (hs_mic, rn_in_hs), (rn_out_hs, call),
             (rn_out_hs, notes)):
    link(a, b)
_objs.append({'id': 99, 'type': 'PipeWire:Interface:Metadata',
              'props': {'metadata.name': 'default'},
              'metadata': [{'key': 'default.audio.sink', 'value': {'name': 'bluez_output.demo'}},
                           {'key': 'default.audio.source', 'value': {'name': 'alsa_input.demo.headset'}}]})
DUMP = json.dumps(_objs + _links)
VOLUMES = {spk: 0.80, hs_out: 0.70, bt_out: 0.65, lap_mic: 0.60, hs_mic: 0.75}


def fake_run(args, timeout=5):
    if args[:1] == ['pw-dump']:
        return DUMP
    if args[:2] == ['wpctl', 'get-volume']:
        return f'Volume: {VOLUMES.get(int(args[2]), 1.0):.2f}'
    if args[:2] == ['wpctl', 'settings']:
        return 'Value: false'
    return ''


class FakeMeter:
    """Animated-looking but static levels: voice on the mic, voice passing."""

    def __init__(self, target, capture_sink=False):
        self.db = -24.0 if capture_sink else (
            -30.0 if pw.is_rn_out(target) else -22.0)

    def stop(self):
        pass


state = tempfile.NamedTemporaryFile('w', suffix='.state', delete=False)
state.write('Output/Audio:application.name:Web\\sBrowser={"volume":1.0, "channelVolumes":[1.0, 1.0], "mute":false}\n'
            'Output/Audio:application.name:Music\\sPlayer={"volume":1.0, "channelVolumes":[0.09, 0.09], "mute":false}\n'
            'Output/Audio:application.name:Video\\sCall={"volume":1.0, "channelVolumes":[1.0, 1.0], "mute":false}\n'
            'Output/Audio:media.role:Notification={"volume":1.0, "channelVolumes":[0.25, 0.25], "mute":false}\n')
state.close()

pw.run = fake_run
pw.LevelMeter = FakeMeter
pw.STATE_FILE = state.name
pw.rn_installed = lambda: True
pw.dfn_installed = lambda: True
pw.rn_enabled = lambda: True
pw.rn_conf_values = lambda: dict(pw.RN_DEFAULTS)
pw.spawn = lambda args: None
import filters  # noqa: E402
filters.preferred_mic = lambda: None  # demo: not the real setting

import filters  # noqa: E402
filters.missing_mics = lambda g=None: {}
filters.engine = lambda: 'deepfilter'
filters.per_mic_enabled = lambda: False
from sound import SoundWindow  # noqa: E402

SHOTS = {  # file: (tab, dark)
    'volume-light.png': ('volume', False),
    'volume-dark.png': ('volume', True),
    'noise-dark.png': ('noise', True),
    'noise-light.png': ('noise', False),
}


def find(widget, cls):
    if isinstance(widget, cls) and widget.get_mapped():
        return widget
    child = widget.get_first_child()
    while child is not None:
        hit = find(child, cls)
        if hit is not None:
            return hit
        child = child.get_next_sibling()
    return None


def save(win, path, dark):
    """Header bar + the page's whole scrollable content, not just what fits
    on screen."""
    header = find(win, Adw.HeaderBar)
    content = find(win, Gtk.ScrolledWindow).get_child()
    if isinstance(content, Gtk.Viewport):  # the full content, not the visible part
        content = content.get_child()
    w, hh, ch = win.get_width(), header.get_height(), content.get_height()
    snap = Gtk.Snapshot()
    bg = Gdk.RGBA()
    bg.parse('#222226' if dark else '#fafafb')
    snap.append_color(bg, Graphene.Rect().init(0, 0, w, hh + ch))
    Gtk.WidgetPaintable.new(header).snapshot(snap, w, hh)
    snap.save()
    snap.translate(Graphene.Point().init(0, hh))
    Gtk.WidgetPaintable.new(content).snapshot(snap, content.get_width(), ch)
    snap.restore()
    tex = win.get_renderer().render_texture(
        snap.to_node(), Graphene.Rect().init(0, 0, w, hh + ch))
    tex.save_to_png(path)
    print('saved', os.path.relpath(path, ROOT), f'{w}x{hh + ch}')


def shoot(name):
    tab, dark = SHOTS[name]
    app = Adw.Application(application_id='io.github.drkamsheh.SoundPanel.Screenshots')

    def activate(app):
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT)
        win = SoundWindow(app)
        win.set_default_size(680, 900)
        win.show_tab(tab)
        win._tab_changed()
        win.present()

        def done():
            save(win, os.path.join(OUT, name), dark)
            app.quit()
            return False
        GLib.timeout_add(3000, done)

    app.connect('activate', activate)
    app.run([])


def main():
    os.makedirs(OUT, exist_ok=True)
    if len(sys.argv) > 1:
        shoot(sys.argv[1])
    else:  # one process per shot, so each starts cleanly in its theme
        import subprocess
        for name in SHOTS:
            subprocess.run([sys.executable, os.path.abspath(__file__), name], check=True)
    os.unlink(state.name)


if __name__ == '__main__':
    main()
