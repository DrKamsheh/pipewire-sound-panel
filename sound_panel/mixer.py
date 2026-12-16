"""Volume tab of the Sound app: every app's volume and your devices, live."""
import os
import sys
import threading
import time

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, GLib, Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pwutil as pw  # noqa: E402

QUIET = 60  # an app's own volume below this (~ -13 dB) is flagged


class VolumeControl(Gtk.Box):
    """Slider + percentage + mute button that ignores refreshes while in use."""

    def __init__(self, on_change, on_mute, maximum=150):
        super().__init__(spacing=8, valign=Gtk.Align.CENTER)
        self._on_change, self._busy_until, self._guard = on_change, 0, False
        self.mute = Gtk.ToggleButton(icon_name='audio-volume-high-symbolic',
                                     valign=Gtk.Align.CENTER,
                                     tooltip_text='Mute')
        self.mute.add_css_class('flat')
        self.mute.connect('toggled', lambda b: None if self._guard else on_mute())
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,
                                              0, maximum, 1)
        self.scale.set_size_request(220, -1)
        self.scale.set_draw_value(False)
        self.scale.add_mark(100, Gtk.PositionType.BOTTOM, None)
        self.scale.connect('value-changed', self._changed)
        self.label = Gtk.Label(width_chars=5, xalign=1)
        self.label.add_css_class('numeric')
        for w in (self.mute, self.scale, self.label):
            self.append(w)

    def _changed(self, scale):
        v = round(scale.get_value())
        self.label.set_text(f'{v}%')
        if not self._guard:
            self._busy_until = time.monotonic() + 1.5
            self._on_change(v)

    def update(self, pct, muted):
        self._guard = True
        if time.monotonic() > self._busy_until:
            self.scale.set_value(pct)
            self.label.set_text(f'{pct}%')
        self.mute.set_active(muted)
        self.mute.set_icon_name('audio-volume-muted-symbolic' if muted
                                else 'audio-volume-high-symbolic')
        self._guard = False


class DeviceGroup(Adw.PreferencesGroup):
    """Device picker (sets the system default) plus its volume."""

    def __init__(self, title, kind, icon):
        super().__init__(title=title)
        self.kind, self.ids, self._guard = kind, [], False
        self.combo = Adw.ComboRow(title='Device')
        self.combo.add_prefix(Gtk.Image(icon_name=icon))
        self.combo.connect('notify::selected', self._picked)
        self.add(self.combo)
        self.vol_row = Adw.ActionRow(title='Volume')
        self.vol = VolumeControl(self._set_volume, self._mute,
                                 maximum=150 if kind == 'sink' else 100)
        self.vol_row.add_suffix(self.vol)
        self.add(self.vol_row)
        self.current = None

    def _picked(self, *_):
        i = self.combo.get_selected()
        if not self._guard and 0 <= i < len(self.ids):
            pw.set_default(self.ids[i])

    def _set_volume(self, pct):
        if self.current is not None:
            pw.set_device_volume(self.current, pct)

    def _mute(self):
        if self.current is not None:
            pw.toggle_mute(self.current)

    def update(self, g, ids, vols):
        self._guard = True
        labels = [g.label(n) for n in ids]
        if ids != self.ids:
            self.ids = ids
            self.combo.set_model(Gtk.StringList.new(labels or ['None found']))
        default = g.default_name(self.kind)
        self.current = next((n for n in ids
                             if g.props(n).get('node.name') == default), None)
        if self.current is not None:
            self.combo.set_selected(ids.index(self.current))
            pct, muted = vols.get(self.current, (0, False))
            self.vol.update(pct, muted)
        self.vol_row.set_sensitive(self.current is not None)
        self._guard = False


class StreamRows:
    """Keeps one row per live app stream inside a group, updating in place."""

    def __init__(self, group, empty_text, playback):
        self.group, self.rows, self.playback = group, {}, playback
        self.empty = Adw.ActionRow(title=empty_text)
        self.empty.add_css_class('dim-label')
        group.add(self.empty)

    def update(self, g, ids, rn_outs):
        for nid in list(self.rows):
            if nid not in ids:
                self.group.remove(self.rows.pop(nid)[0])
        for nid in ids:
            if nid not in self.rows:
                row = Adw.ActionRow(title=GLib.markup_escape_text(g.app_name(nid)))
                icon = g.props(nid).get('application.icon-name')
                row.add_prefix(Gtk.Image(
                    icon_name=icon or ('audio-x-generic-symbolic' if self.playback
                                       else 'audio-input-microphone-symbolic'),
                    pixel_size=24))
                ctl = None
                if self.playback:
                    n_ch = g.stream_volume(nid)[2]
                    ctl = VolumeControl(
                        lambda v, n=nid, c=n_ch: pw.set_stream_volume(n, v, c),
                        lambda n=nid: pw.toggle_mute(n))
                    row.add_suffix(ctl)
                self.group.add(row)
                self.rows[nid] = (row, ctl)
            row, ctl = self.rows[nid]
            if self.playback:
                pct, muted, _ = g.stream_volume(nid)
                ctl.update(pct, muted)
                dests = [g.label(d) for d in g.feeds_from(nid)]
                sub = 'Playing on ' + (', '.join(dests) or 'nothing')
                if pct < QUIET and not muted:
                    sub = f'⚠ This app’s own volume is low ({pct}%). ' + sub
                    row.add_css_class('warning')
                else:
                    row.remove_css_class('warning')
            else:
                srcs = g.feeds_into(nid)
                if srcs & rn_outs:
                    sub = '✓ Noise-cancelled'
                    row.remove_css_class('warning')
                else:
                    names = ', '.join(g.label(s) for s in srcs) or 'nothing yet'
                    sub = f'⚠ Raw mic ({names}): skips noise cancelling'
                    row.add_css_class('warning')
            row.set_subtitle(GLib.markup_escape_text(sub))
        self.empty.set_visible(not ids)


class QuickSwitches(Adw.PreferencesGroup):
    """On/off switches for noise cancelling and each device's input/output."""

    def __init__(self, open_noise):
        super().__init__(
            title='Quick switches',
            description='Turn something off to track down a problem, then '
                        'switch it back on. Your choice is kept after a restart.')
        self.rows, self.sig, self._guard = {}, None, False
        self.nc = self._row('nc', 'Noise cancelling',
                            'Cleans the default mic for every app',
                            'audio-input-microphone-symbolic',
                            lambda on: pw.rn_set_enabled(on))
        gear = Gtk.Button(icon_name='emblem-system-symbolic',
                          valign=Gtk.Align.CENTER,
                          tooltip_text='Noise cancelling settings')
        gear.add_css_class('flat')
        gear.connect('clicked', lambda *_: open_noise())
        self.nc.add_suffix(gear)

    def _row(self, key, title, subtitle, icon, action):
        row = Adw.SwitchRow(title=GLib.markup_escape_text(title),
                            subtitle=GLib.markup_escape_text(subtitle))
        row.add_prefix(Gtk.Image(icon_name=icon))
        row.connect('notify::active', self._toggled, action)
        self.add(row)
        self.rows[key] = row
        return row

    def _toggled(self, row, _pspec, action):
        if self._guard:
            return
        on = row.get_active()
        row.set_sensitive(False)

        def work():
            action(on)
            time.sleep(1.5)
            GLib.idle_add(row.set_sensitive, True)
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _set_card(key, kind, on):
        card = next((c for c in pw.cards() if c.key == key), None)
        if card is None:
            return
        cur = set(card.cur['kinds']) if card.cur_name not in (None, 'off') else set()
        if kind == 'both':
            want = {pw.SINK, pw.SOURCE} if on else set()
        elif card.bt:
            want = {pw.SINK} if on else set()
        else:
            k = pw.SINK if kind == 'out' else pw.SOURCE
            want = cur | {k} if on else cur - {k}
        card.set_kinds(want)

    def update(self, cards, bt_mics, speakers, rn_on):
        entries = []  # key, title, subtitle, icon, action, state
        if pw.rn_installed():
            entries.append(('nc', None, None, None, None, rn_on))
        for c in sorted(cards, key=lambda c: c.label):
            for kind, state in c.switches():
                headset = c.bt or 'headset' in c.label.lower()
                if kind == 'out':
                    title, sub = f'{c.label} output', 'Sound coming out of this device'
                    icon = 'audio-headphones-symbolic' if headset else 'audio-speakers-symbolic'
                elif kind == 'in':
                    title, sub = f'{c.label} microphone', 'Sound going in from this device'
                    icon = 'audio-input-microphone-symbolic'
                else:
                    title, sub = f'{c.label} speakers & mics', \
                        'This device can only turn both off together'
                    icon = 'audio-card-symbolic'
                entries.append((f'{c.key}:{kind}', title, sub, icon,
                                lambda on, k=c.key, kd=kind: self._set_card(k, kd, on),
                                state))
                if c.bt:
                    entries.append((
                        'btmic', f'{c.label} microphone',
                        'Off keeps Bluetooth headphones in high-quality sound and '
                        'removes their call mode. Switching pauses sound a few seconds.',
                        'audio-input-microphone-symbolic',
                        lambda on: pw.set_bt_mics(on), bt_mics))
        for s in speakers:
            title = 'Speakers: sound card switch'
            if len(speakers) > 1:
                title += f' ({s.name})'
            entries.append((s.key, title, '', 'audio-speakers-symbolic',
                            s.set, s.on))
        sig = [e[0] for e in entries]
        if sig != self.sig:
            self.sig = sig
            for key in list(self.rows):
                if key != 'nc':
                    self.remove(self.rows.pop(key))
            for key, title, sub, icon, action, _ in entries:
                if key != 'nc' and key not in self.rows:
                    self._row(key, title, sub, icon, action)
        self.nc.set_visible('nc' in sig)
        self._guard = True
        for key, *_, state in entries:
            row = self.rows.get(key)
            if row is not None and row.get_sensitive():
                row.set_active(state)
            if row is not None and key.startswith('hwspk:'):
                row.set_subtitle(
                    'On: sound can reach the speakers' if state else
                    '⚠ Off: the speakers stay silent at any volume. '
                    'Switch on to fix “no sound”.')
                if state:
                    row.remove_css_class('warning')
                else:
                    row.add_css_class('warning')
        self._guard = False


class MixerPage(Adw.Bin):
    """The Volume tab. `open_noise` switches to the Noise Cancelling tab."""

    def __init__(self, open_noise):
        super().__init__()
        page = Adw.PreferencesPage()
        self.quick = QuickSwitches(open_noise)
        self.out = DeviceGroup('Sound output', 'sink', 'audio-speakers-symbolic')
        self.mic = DeviceGroup('Microphone', 'source',
                               'audio-input-microphone-symbolic')

        play = Adw.PreferencesGroup(
            title='Apps playing sound',
            description='Each app has its own volume on top of the output volume.')
        self.play_rows = StreamRows(play, 'Nothing is playing right now', True)
        rec = Adw.PreferencesGroup(title='Apps using the microphone')
        self.rec_rows = StreamRows(rec, 'No app is using the microphone', False)

        saved = Adw.PreferencesGroup(
            title='Remembered app volumes',
            description='Each app starts at the volume it had last time. '
                        'To raise a low one, play something in that app and '
                        'move its slider above; the new level is remembered.')
        self.saved_exp = Adw.ExpanderRow(title='Remembered volumes')
        saved.add(self.saved_exp)
        self.saved_rows, self.saved_sig = [], None

        for grp in (self.quick, self.out, self.mic, play, rec, saved):
            page.add(grp)
        self.set_child(page)

        self._busy = False
        self.refresh()
        GLib.timeout_add(1000, self.refresh)

    # Read the graph off the UI thread, then apply it.
    def refresh(self):
        if not self._busy:
            self._busy = True
            threading.Thread(target=self._collect, daemon=True).start()
        return True

    def _collect(self):
        g = pw.Graph()
        if pw.fix_default_mic(g):  # RNNoise must wrap a real mic
            time.sleep(0.5)
            g = pw.Graph()
        sinks, mics = g.sinks(), g.mics()
        vols = {n: pw.device_volume(n) for n in sinks + mics}
        saved = pw.saved_volumes()
        quick = (pw.cards(), pw.bt_mics_enabled(), pw.speaker_switches())
        GLib.idle_add(self._apply, g, sinks, mics, vols, saved, quick)

    def _apply(self, g, sinks, mics, vols, saved, quick):
        self._busy = False
        rn_outs = g.rn_outputs()
        self.quick.update(*quick, bool(rn_outs))
        self.out.update(g, sinks, vols)
        self.mic.update(g, mics, vols)
        self.play_rows.update(g, g.playing(), rn_outs)
        self.rec_rows.update(g, g.recording(), rn_outs)
        self._apply_saved(saved)
        return False

    def _apply_saved(self, saved):
        sig = [(e['name'], e['pct'], e['muted']) for e in saved]
        if sig == self.saved_sig:
            return
        self.saved_sig = sig
        for r in self.saved_rows:
            self.saved_exp.remove(r)
        self.saved_rows = []
        low = 0
        for e in saved:
            title = e['name'] + (' (sound type)' if e['kind'] == 'type' else '')
            row = Adw.ActionRow(title=GLib.markup_escape_text(title))
            txt = 'muted' if e['muted'] else f"{e['pct']}%"
            lab = Gtk.Label(label=txt)
            if e['muted'] or e['pct'] < QUIET:
                low += 1
                lab.add_css_class('warning')
                row.add_prefix(Gtk.Image(icon_name='dialog-warning-symbolic'))
            row.add_suffix(lab)
            self.saved_exp.add_row(row)
            self.saved_rows.append(row)
        self.saved_exp.set_subtitle(
            f'{low} app(s) start quiet or muted' if low else 'All at normal levels')

