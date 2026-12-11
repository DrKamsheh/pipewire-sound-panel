"""Noise Cancelling tab of the Sound app: switch RNNoise, tune it live, watch it."""
import os
import subprocess
import sys
import threading
import time

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, GLib, Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pwutil as pw  # noqa: E402
import filters  # noqa: E402

CACHE = os.path.expanduser('~/.cache/sound-panel')
PRESETS = [  # name, threshold, grace, help
    ('Gentle', 30.0, 300.0, 'Keeps every word, lets more noise through'),
    ('Balanced', 40.0, 200.0, 'Good for most rooms'),
    ('Strong', 60.0, 150.0, 'Noisy places; may clip very soft words'),
]
SLIDERS = [  # key, title, subtitle, min, max, step, unit
    ('threshold', 'Voice detection',
     'Higher mutes more noise but may cut quiet words', 0, 95, 5, '%'),
    ('grace', 'Hold after speaking',
     'How long the mic stays open after you stop talking', 0, 1000, 50, ' ms'),
    ('retro', 'Catch word starts',
     'Opens slightly earlier so first syllables are not clipped', 0, 200, 10, ' ms'),
]
METER_MIN = -70.0


def db_to_frac(db):
    return min(max((db - METER_MIN) / -METER_MIN, 0.0), 1.0)


class NoisePage(Adw.Bin):
    """Live meters only run while the tab is shown (see set_active)."""

    def __init__(self):
        super().__init__()
        self.active, self.mic_name = False, None
        self.values = pw.rn_conf_values()
        self._guard, self._save_id, self._busy = False, 0, False
        self.meters, self.meter_targets = {}, {}

        self.toast = Adw.ToastOverlay()
        page = Adw.PreferencesPage()

        # --- on/off + status ------------------------------------------------
        top = Adw.PreferencesGroup()
        self.switch = Adw.SwitchRow(
            title='Noise cancelling',
            subtitle='Cleans the default mic for every app (runs offline)')
        self.switch.connect('notify::active', self._toggled)
        top.add(self.switch)
        self._engines = list(filters.ENGINES)
        self.engine_row = Adw.ComboRow(
            title='Strength',
            model=Gtk.StringList.new([filters.ENGINES[e] for e in self._engines]))
        self.engine_row.add_prefix(Gtk.Image(icon_name='preferences-system-symbolic'))
        self.engine_row.set_selected(self._engines.index(filters.engine()))
        self.engine_row.set_sensitive(pw.dfn_installed())
        self.engine_row.connect('notify::selected', self._engine_changed)
        top.add(self.engine_row)
        self.mic_row = Adw.ActionRow(title='Cleaning')
        self.mic_row.add_prefix(Gtk.Image(icon_name='audio-input-microphone-symbolic'))
        top.add(self.mic_row)
        self.apps_row = Adw.ActionRow(title='Used by')
        self.apps_row.add_prefix(Gtk.Image(icon_name='application-x-executable-symbolic'))
        top.add(self.apps_row)
        self._guard = False
        self.mics_row = Adw.SwitchRow(title='Also clean mics apps pick directly')
        self.mics_row.add_prefix(Gtk.Image(icon_name='audio-input-microphone-symbolic'))
        self.add_btn = Gtk.Button(label='Add new mics', valign=Gtk.Align.CENTER,
                                  visible=False)
        self.add_btn.add_css_class('suggested-action')
        self.add_btn.connect('clicked', self._add_mics)
        self.mics_row.add_suffix(self.add_btn)
        self.mics_row.connect('notify::active', self._per_mic_toggled)
        top.add(self.mics_row)
        page.add(top)

        # --- live meters -----------------------------------------------------
        live = Adw.PreferencesGroup(
            title='Live',
            description='Talk, then go quiet: the lower bar should drop to '
                        'nothing while the upper one still shows room noise.')
        self.bar_raw = self._meter_row(live, 'Your mic', 'What the mic hears')
        self.bar_clean = self._meter_row(live, 'What apps hear', 'After noise cancelling')
        self.state_row = Adw.ActionRow(title='Status')
        self.state_lbl = Gtk.Label(label='…')
        self.state_lbl.add_css_class('heading')
        self.state_row.add_suffix(self.state_lbl)
        live.add(self.state_row)
        page.add(live)

        # --- settings -------------------------------------------------------
        sets = self.sets = Adw.PreferencesGroup(
            title='Settings', description='Changes apply instantly and are kept after a restart.')
        preset_row = Adw.ActionRow(title='Preset')
        box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        self.preset_btns = []
        first = None
        for name, thr, grace, tip in PRESETS:
            b = Gtk.ToggleButton(label=name, tooltip_text=tip)
            if first:
                b.set_group(first)
            first = first or b
            b.connect('toggled', self._preset, thr, grace)
            box.append(b)
            self.preset_btns.append((b, thr, grace))
        preset_row.add_suffix(box)
        sets.add(preset_row)
        self.scales = {}
        for key, title, sub, lo, hi, step, unit in SLIDERS:
            row = Adw.ActionRow(title=title, subtitle=sub)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
            sc.set_size_request(180, -1)
            sc.set_draw_value(False)
            lbl = Gtk.Label(width_chars=7, xalign=1)
            lbl.add_css_class('numeric')
            sc.connect('value-changed', self._slid, key, lbl, unit, step)
            row.add_suffix(sc)
            row.add_suffix(lbl)
            sets.add(row)
            self.scales[key] = (sc, lbl, unit)
        reset = Adw.ButtonRow(title='Reset to defaults')
        reset.connect('activated', lambda *_: self._apply_values(dict(pw.RN_DEFAULTS)))
        sets.add(reset)
        self.sets_group = sets
        page.add(sets)
        self.engine_row.set_subtitle(self._engine_subtitle())
        sets.set_visible(filters.engine() == 'rnnoise')

        # --- A/B test ---------------------------------------------------------
        test = Adw.PreferencesGroup(
            title='Hear the difference',
            description='Records 6 seconds from the mic, before and after cleaning.')
        self.rec_row = Adw.ButtonRow(title='Record a 6-second test',
                                     start_icon_name='media-record-symbolic')
        self.rec_row.connect('activated', self._record_test)
        test.add(self.rec_row)
        self.play_raw = Adw.ButtonRow(title='Play original',
                                      start_icon_name='media-playback-start-symbolic')
        self.play_clean = Adw.ButtonRow(title='Play cleaned',
                                        start_icon_name='media-playback-start-symbolic')
        self.play_raw.connect('activated', self._play, 'raw')
        self.play_clean.connect('activated', self._play, 'clean')
        for r in (self.play_raw, self.play_clean):
            r.set_sensitive(False)
            test.add(r)
        self.test_group = test
        page.add(test)

        self.toast.set_child(page)
        self.set_child(self.toast)

        self._show_values(self.values)
        self.refresh()
        GLib.timeout_add(1000, self.refresh)
        GLib.timeout_add(50, self._tick)

    # --- widgets helpers --------------------------------------------------------
    def _meter_row(self, group, title, sub):
        row = Adw.ActionRow(title=title, subtitle=sub)
        bar = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER)
        bar.set_size_request(240, 10)
        bar.add_offset_value('low', 0.55)
        bar.add_offset_value('high', 0.85)
        bar.add_offset_value('full', 1.0)
        row.add_suffix(bar)
        group.add(row)
        return bar

    def _show_values(self, vals):
        self._guard = True
        for key, (sc, lbl, unit) in self.scales.items():
            if key in vals:
                sc.set_value(vals[key])
                lbl.set_text(f'{vals[key]:.0f}{unit}')
        for b, thr, grace in self.preset_btns:
            b.set_active(vals.get('threshold') == thr and vals.get('grace') == grace)
        self._guard = False

    # --- settings ----------------------------------------------------------------
    def _apply_values(self, vals):
        for key, v in vals.items():
            self.values[key] = v
            pw.rn_set_live(key, v)
        self._show_values(self.values)
        self._queue_save()

    def _preset(self, btn, thr, grace):
        if btn.get_active() and not self._guard:
            self._apply_values({'threshold': thr, 'grace': grace})

    def _slid(self, sc, key, lbl, unit, step):
        v = round(sc.get_value() / step) * step
        lbl.set_text(f'{v:.0f}{unit}')
        if self._guard or v == self.values.get(key):
            return
        self.values[key] = float(v)
        pw.rn_set_live(key, float(v))
        self._guard = True
        for b, thr, grace in self.preset_btns:
            b.set_active(self.values['threshold'] == thr and self.values['grace'] == grace)
        self._guard = False
        self._queue_save()

    def _queue_save(self):
        if self._save_id:
            GLib.source_remove(self._save_id)
        self._save_id = GLib.timeout_add(700, self._save)

    def _save(self):
        self._save_id = 0
        pw.rn_save(self.values)
        return False

    def _toggled(self, *_):
        if self._guard:
            return
        on = self.switch.get_active()
        self.switch.set_sensitive(False)
        self.toast.add_toast(Adw.Toast(title='Turning noise cancelling ' +
                                       ('on…' if on else 'off…'), timeout=2))

        def work():
            pw.rn_set_enabled(on)
            time.sleep(1.5)
            GLib.idle_add(self.switch.set_sensitive, True)
        threading.Thread(target=work, daemon=True).start()

    # --- live status -------------------------------------------------------------
    def refresh(self):
        if not self._busy:
            self._busy = True
            threading.Thread(target=lambda: GLib.idle_add(self._apply, pw.Graph()),
                             daemon=True).start()
        return True

    def _apply(self, g):
        self._busy = False
        rn_outs, rn_ins = g.rn_outputs(), g.rn_inputs()
        on = bool(rn_outs)
        if self.switch.get_sensitive():
            self._guard = True
            self.switch.set_active(on)
            self._guard = False
        self.sets_group.set_sensitive(on)
        self.test_group.set_sensitive(on)
        mic_name = g.default_name('source')
        mic_id = g.by_name(mic_name) if mic_name else None
        if not pw.rn_installed():
            self.mic_row.set_subtitle('Not set up on this computer')
        elif not on:
            self.mic_row.set_subtitle('Off: apps get the raw mic')
        else:
            src = sorted({g.label(s) for i in rn_ins for s in g.feeds_into(i)
                          if g.is_device(s)})
            self.mic_row.set_subtitle(GLib.markup_escape_text(
                ', '.join(src)
                or (g.label(mic_id) + ' (starts when an app records)' if mic_id else 'No mic found')))
        users = sorted({g.app_name(n) for o in rn_outs for n in g.feeds_from(o)
                        if not g.is_own(n) and not g.props(n).get('node.link-group')})
        self._update_mics(g, len(rn_outs) - 1 if on else 0)
        self.apps_row.set_subtitle(GLib.markup_escape_text(
            ', '.join(users) or 'No app is recording right now'))
        if on:
            # live values from the running filter win over the file
            live = g.rn_values()
            if live and any(abs(live.get(k, v) - v) > 0.5 for k, v in self.values.items()) \
                    and not self._save_id:
                self.values.update(live)
                self._show_values(self.values)
        self.mic_name = mic_name
        self._meters(on, mic_name)
        return False

    def _update_mics(self, g, n_filters):
        per_mic = filters.per_mic_enabled()
        missing = filters.missing_mics(g) if pw.rn_installed() else {}
        if self.mics_row.get_sensitive():
            self._guard = True
            self.mics_row.set_active(per_mic)
            self._guard = False
        if missing:
            sub = 'New mic without its own filter: ' + ', '.join(missing.values())
        elif per_mic:
            sub = (f'On for {n_filters} mic(s). Each adds an “Noise cancelling · …” '
                   'entry to your desktop’s microphone list.')
        else:
            sub = ('Off: apps set to “Default” are cleaned; an app set to a '
                   'specific mic in its own settings gets the raw mic. '
                   'On adds one “Noise cancelling · …” entry per mic to your desktop’s list.')
        self.mics_row.set_subtitle(GLib.markup_escape_text(sub))
        self.add_btn.set_visible(bool(missing))

    def _engine_subtitle(self):
        if not pw.dfn_installed():
            return ('Standard only. For the Strong engine (best on noisy '
                    'streets), run ./install.sh --with-deepfilternet')
        if filters.engine() == 'deepfilter':
            return ('Strong (DeepFilterNet): best on noisy streets, keeps your voice '
                    'natural. Uses more CPU; adds ~40 ms delay')
        return 'Standard (RNNoise): very light on CPU. Strong works better in loud noise'

    def _engine_changed(self, *_):
        name = self._engines[self.engine_row.get_selected()]
        if name == filters.engine():
            return
        self.engine_row.set_sensitive(False)

        def work():
            filters.set_engine(name)
            time.sleep(1.5)
            GLib.idle_add(self._engine_applied)
        threading.Thread(target=work, daemon=True).start()

    def _engine_applied(self):
        self.engine_row.set_sensitive(pw.dfn_installed())
        self.engine_row.set_subtitle(self._engine_subtitle())
        self.sets.set_visible(filters.engine() == 'rnnoise')
        self.toast.add_toast(Adw.Toast(
            title=f'Noise cancelling: {filters.ENGINES[filters.engine()]}', timeout=3))
        self.refresh()

    def _per_mic_toggled(self, *_):
        if self._guard:
            return
        on = self.mics_row.get_active()
        self.mics_row.set_sensitive(False)

        def work():
            filters.set_per_mic(on)
            time.sleep(1.5)
            GLib.idle_add(self.mics_row.set_sensitive, True)
        threading.Thread(target=work, daemon=True).start()

    def _add_mics(self, *_):
        self.add_btn.set_sensitive(False)

        def work():
            filters.write()
            pw.run(['systemctl', '--user', 'restart', 'filter-chain'], timeout=15)
            time.sleep(1.5)
            GLib.idle_add(self.add_btn.set_sensitive, True)
            GLib.idle_add(lambda: self.toast.add_toast(
                Adw.Toast(title='Filters added for the new mics', timeout=3)))
        threading.Thread(target=work, daemon=True).start()

    def set_active(self, active):
        """Start the meters when the tab is shown, stop them when hidden."""
        self.active = active
        if active:
            self.refresh()
        else:
            self._meters(False, None)

    def _meters(self, on, mic_name):
        if not self.active:
            on, mic_name = False, None
        want = {'raw': mic_name, 'clean': pw.RN_OUT if on else None}
        for key, target in want.items():
            if self.meter_targets.get(key) != target:
                if key in self.meters:
                    self.meters.pop(key).stop()
                self.meter_targets[key] = target
                if target:
                    self.meters[key] = pw.LevelMeter(target)

    def _tick(self):
        raw = self.meters.get('raw')
        clean = self.meters.get('clean')
        rdb = raw.db if raw else -90
        cdb = clean.db if clean else -90
        self.bar_raw.set_value(db_to_frac(rdb))
        self.bar_clean.set_value(db_to_frac(cdb))
        if not clean:
            txt = 'Off'
        elif cdb > -55:
            txt = '🎙 Voice passing through'
        elif rdb > -60:
            txt = '🔇 Noise muted'
        else:
            txt = 'Quiet'
        self.state_lbl.set_text(txt)
        return True

    # --- A/B test ----------------------------------------------------------------
    def _record_test(self, *_):
        os.makedirs(CACHE, exist_ok=True)
        mic = self.mic_name
        if not mic:
            return
        self.rec_row.set_sensitive(False)
        self.rec_row.set_title('Recording… talk, then pause a moment')
        props = f'{{ application.name = "{pw.PANEL_TAG}" }}'
        procs = [subprocess.Popen(
            ['timeout', '6', 'pw-record', '--target', tgt, '--channels', '1',
             '-P', props, os.path.join(CACHE, f'{name}.wav')],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for name, tgt in (('raw', mic), ('clean', pw.RN_OUT))]

        def wait():
            for p in procs:
                p.wait()
            GLib.idle_add(self._recorded)
        threading.Thread(target=wait, daemon=True).start()

    def _recorded(self):
        self.rec_row.set_title('Record again')
        self.rec_row.set_sensitive(True)
        self.play_raw.set_sensitive(True)
        self.play_clean.set_sensitive(True)
        return False

    def _play(self, _row, name):
        pw.spawn(['pw-play', '-P', f'{{ application.name = "{pw.PANEL_TAG}" }}',
                  os.path.join(CACHE, f'{name}.wav')])

    def shutdown(self):
        for m in self.meters.values():
            m.stop()
        self.meters.clear()
        if self._save_id:
            GLib.source_remove(self._save_id)
            self._save()

